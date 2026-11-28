"""Generate pixel art with per-asset provider fallback."""
import base64
from collections import Counter, deque
from http.client import HTTPException
import io
import json
import logging
import hashlib
import re
import shutil
from tempfile import TemporaryDirectory
from threading import Lock
import os
from pathlib import Path
from time import sleep
from PIL import Image, ImageFilter, ImageOps
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger(__name__)
# ImageClient instances are per level, but provider credit belongs to the account.
_exhausted_retro_keys = set()
_exhausted_pixel_keys = set()
_scenery_lock = Lock()


class ImageGenerationError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def visual_name(value):
    return value["name"] if isinstance(value, dict) else value


def scenery_items(config):
    world = config.get("world_physics", {})
    for item in (*world.get("obstacles", []), *world.get("structures", {}).values(), *world.get("hazards", []),
                 *config["theme"].get("environment", {}).get("props", [])):
        if isinstance(item, dict):
            yield item


def clean_sprite_background(image):
    image = image.convert("RGBA")
    w, h = image.size
    pixels = image.load()
    border = [pixels[x,y] for x in range(w) for y in (0,h-1)]
    border.extend(pixels[x,y] for y in range(1,h-1) for x in (0,w-1))
    opaque = [p[:3] for p in border if p[3] >= 128]
    if not opaque:
        return frame_character(image)
    def bucket(rgb):
        return tuple(v//16 for v in rgb)
    dominant = Counter(map(bucket,opaque)).most_common(1)[0][0]
    samples = [rgb for rgb in opaque if bucket(rgb)==dominant]
    background = tuple(sum(rgb[i] for rgb in samples)/len(samples) for i in range(3))
    brightness = sum(background)/3
    alpha = bytearray(image.getchannel("A").tobytes())
    seen = bytearray(w*h)
    queue = deque()

    def visit(x, y):
        i = y*w+x
        if seen[i]:
            return
        seen[i] = 1
        r,g,b,_ = pixels[x,y]
        if not alpha[i] or ((r-background[0])**2 + (g-background[1])**2 + (b-background[2])**2 < 70**2):
            alpha[i] = 0
            queue.append((x,y))

    for x in range(w):
        visit(x,0)
        visit(x,h-1)
    for y in range(h):
        visit(0,y)
        visit(w-1,y)
    while queue:
        x,y = queue.popleft()
        if x: visit(x-1,y)
        if y: visit(x,y-1)
        if x+1<w: visit(x+1,y)
        if y+1<h: visit(x,y+1)
    for y in range(h):
        for x in range(w):
            r,g,b,_ = pixels[x,y]
            if (max(background)-min(background)<24 and max(r,g,b)-min(r,g,b)<18
                    and abs((r+g+b)/3-brightness)<25):
                alpha[y*w+x] = 0
    mask = Image.frombytes("L",(w,h),bytes(alpha))
    image.putalpha(Image.composite(mask.filter(ImageFilter.GaussianBlur(.5)), mask, mask))
    return frame_character(image)


cutout = clean_sprite_background


def frame_character(image):
    bounds = image.getchannel("A").getbbox()
    canvas = Image.new("RGBA",(128,128))
    if bounds:
        body = image.crop(bounds)
        scale = min(92/body.height, 120/body.width)
        body = body.resize(tuple(max(1,round(n*scale)) for n in body.size), Image.Resampling.NEAREST)
        canvas.paste(body,((128-body.width)//2,116-body.height))
    return canvas



class ImageClient:
    def __init__(self):
        load_dotenv(dotenv_path=REPO_ROOT / ".env", override=True)
        base = os.getenv("IMAGE_BASE_URL") or os.getenv("LLM_BASE_URL", "http://localhost:3001/v1")
        self.base = base.rstrip("/")
        if not self.base.endswith("/v1"):
            self.base += "/v1"
        self.key = os.getenv("IMAGE_API_KEY") or os.getenv("LLM_API_KEY")
        self.use_pixellab = os.getenv("USE_PIXELLAB", "").strip().lower() in {"1", "true", "yes", "on"}
        self._pixel_key = os.getenv("PIXELLAB_API_KEY", "").strip()
        self.pixel_base = (os.getenv("PIXELLAB_BASE_URL") or "https://api.pixellab.ai/v1").strip().rstrip("/")
        self.model = os.getenv("IMAGE_MODEL") or "@cf/black-forest-labs/flux-1-schnell"
        self.retro_key = os.getenv("RETRODIFFUSION_API_KEY", "").strip()
        self.provider = (os.getenv("IMAGE_PROVIDER") or "auto").strip().lower()
        self.providers = {}
        self.provider_errors = []

    @property
    def pixel_key(self):
        if self.use_pixellab and self._pixel_key not in _exhausted_pixel_keys:
            return self._pixel_key
        return ""

    def _credit_exhausted(self):
        _exhausted_pixel_keys.add(self._pixel_key)
        return ImageGenerationError("PixelLab credit exhausted", 402)

    def scenery(self, directory, theme, item):
        if not self.pixel_key:
            raise ImageGenerationError("PixelLab is unavailable")
        def slug(text):
            return re.sub("[^a-z0-9]+", "-", text.lower()).strip("-")[:48]
        name = item["name"]
        digest = hashlib.sha256(json.dumps([theme,name]).encode()).hexdigest()[:12]
        stem = f"{slug(theme)}-{slug(name)}-{digest}"
        relative = Path("assets") / f"{stem}_prop.png"
        cache = REPO_ROOT / "generated" / ".scenery-cache"
        cached = cache / relative.name
        prompt = (f"Isolated 16-bit low top-down isometric pixel art of {name}. "
                  f"{item.get('visualPrompt', name)}. Role: {item.get('role', 'scenery')}. Setting: {theme}. Palette: "
                  f"{item.get('primaryColor','')} {item.get('accentColor','')}. Transparent background, no text.")
        with _scenery_lock:
            cache.mkdir(parents=True, exist_ok=True)
            if not cached.exists():
                with TemporaryDirectory(dir=cache) as scratch:
                    asset = self._generate_with("pixellab", prompt, Path(scratch), stem, "prop")
                    (Path(scratch)/asset).replace(cached)
            (directory/relative.parent).mkdir(parents=True,exist_ok=True)
            shutil.copyfile(cached,directory/relative)
        return relative.as_posix()

    def animate(self, directory, asset, description):
        """Build a four-frame horizontal sheet from PixelLab's 64px text animation."""
        if self.provider == "retrodiffusion" and self.retro_key not in _exhausted_retro_keys:
            raise ImageGenerationError("PixelLab animation disabled by Retro Diffusion provider lock")
        if not self.pixel_key:
            raise ImageGenerationError("PixelLab is unavailable")
        source = directory / asset
        relative = Path(asset).with_stem(source.stem + "_anim")
        try:
            with Image.open(source) as image:
                reference = image.convert("RGBA").resize((64, 64), Image.Resampling.NEAREST)
            buffer = io.BytesIO()
            reference.save(buffer, format="PNG")
            payload = {
                "image_size": {"width": 64, "height": 64}, "description": description,
                "action": "Four-frame in-place motion cycle natural to this subject, including a resting pose. Preserve its silhouette and keep it centered.",
                "n_frames": 4, "direction": "south", "view": "low top-down",
                "reference_image": {"type": "base64", "base64": base64.b64encode(buffer.getvalue()).decode("ascii")},
            }
            request = Request(self.pixel_base + "/animate-with-text", json.dumps(payload).encode(), {
                "Authorization": f"Bearer {self.pixel_key}", "Content-Type": "application/json",
                "User-Agent": "ur2phd-generator/1.0",
            })
            with urlopen(request, timeout=20) as response:
                frames = json.load(response)["images"]
            if not isinstance(frames, list) or len(frames) != 4:
                raise ValueError("PixelLab animation needs four frames")
            sheet = Image.new("RGBA", (512, 128))
            for index, frame in enumerate(frames):
                encoded = frame["base64"].split(",")[-1]
                with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as image:
                    if image.width != image.height:
                        raise ValueError("Expected square animation frames")
                    cell = image.convert("RGBA").resize((128, 128), Image.Resampling.NEAREST)
                    if not cell.getchannel("A").getbbox():
                        raise ValueError("Empty animation frame")
                    sheet.paste(cell, (index * 128, 0))
            sheet.save(directory / relative, format="PNG")
        except HTTPError as error:
            error.close()
            if error.code == 402:
                raise self._credit_exhausted() from error
            raise ImageGenerationError(str(error), error.code) from error
        except (OSError, HTTPException, ValueError, KeyError, AttributeError, TypeError,
                SyntaxError, Image.DecompressionBombError) as exc:
            raise ImageGenerationError(str(exc)) from exc
        return relative.as_posix()

    def generate(self, prompt, directory, run_slug, slot):
        order = ["retrodiffusion", "pixellab", "cloudflare"]
        if self.provider != "auto":
            if self.provider not in order:
                raise ImageGenerationError(f"Unknown IMAGE_PROVIDER: {self.provider}")
            order = order[order.index(self.provider):]
        if self.provider == "retrodiffusion":
            order = ["retrodiffusion", "pixellab"]
        if self.retro_key in _exhausted_retro_keys and "retrodiffusion" in order:
            order.remove("retrodiffusion")
        order = [p for p in order if (p != "retrodiffusion" or self.retro_key or self.provider == p) and (p != "pixellab" or self.pixel_key)]
        if self.provider == "pixellab" and not self.pixel_key:
            order = []
        failures = []
        for index, provider in enumerate(order):
            try:
                if provider == "retrodiffusion" and not self.retro_key:
                    raise ImageGenerationError("RETRODIFFUSION_API_KEY is missing")
                path = self._generate_with(provider, prompt, directory, run_slug, slot)
            except ImageGenerationError as exc:
                if provider == "pixellab" and exc.status == 402:
                    if self.provider == "pixellab":
                        break
                    continue
                reason = f"{provider}: {exc}"
                status = exc.status
                detail = str(exc) if provider == "retrodiffusion" else str(exc)[:500]
                self.provider_errors.append(dict(slot=slot, provider=provider, status=status, message=detail))
                if provider == "retrodiffusion":
                    message = detail.lower().replace("_", " ")
                    if status == 402 or any(term in message for term in ("insufficient balance", "not enough balance", "balance exhausted")):
                        _exhausted_retro_keys.add(self.retro_key)
                    elif self.provider == "retrodiffusion":
                        del order[index+1:]
                following = order[index+1] if index+1 < len(order) else "procedural"
                logger.warning("[image_client] %s failed (status=%s): %s -> falling back to %s",
                               provider, status or "unavailable", detail, following)
                failures.append(reason)
                continue
            self.providers[slot] = provider
            return path
        self.providers[slot] = "procedural"
        raise ImageGenerationError("; ".join(failures) or f"No key configured for {self.provider}")

    def _generate_with(self, provider, prompt, directory, run_slug, slot):
        headers = {"Content-Type": "application/json", "User-Agent": "ur2phd-generator/1.0"}
        scene = slot == "backgroundSprite"
        if provider == "retrodiffusion":
            endpoint = "https://api.retrodiffusion.ai/v1/inferences"
            headers["X-RD-Token"] = self.retro_key
            width, height = (384, 216) if scene else (128, 128)
            if not scene:
                prompt += ". Centered pixel-art subject with a clear silhouette on a solid white background."
            payload = dict(width=width, height=height, prompt=prompt, num_images=1,
                           prompt_style="rd_plus__environment" if scene else "rd_fast__game_asset")
        elif provider == "pixellab":
            endpoint = self.pixel_base + "/generate-image-pixflux"
            headers["Authorization"] = f"Bearer {self.pixel_key}"
            size = {"width": 320, "height": 180} if scene else {"width": 128, "height": 128}
            if not scene:
                prompt = prompt.replace("pure solid #FFFFFF background", "transparent background")
            payload = dict(description=prompt, image_size=size, no_background=not scene)
        else:
            endpoint = self.base + "/images/generations"
            if self.key:
                headers["Authorization"] = f"Bearer {self.key}"
            prompt = "16-bit top-down RPG pixel art, crisp pixel grid, flat shading, no anti-aliasing. " + prompt
            payload = dict(model=self.model, prompt=prompt, size="512x512", n=1, response_format="b64_json")
        suffix = "background" if scene else slot
        relative = Path("assets") / f"{run_slug}_{suffix}.png"
        target = directory / relative
        status = None
        try:
            request = Request(endpoint, json.dumps(payload).encode(), headers)
            for attempt in range(2):
                try:
                    with urlopen(request, timeout=30) as response:
                        status = getattr(response, "status", 200)
                        if status != 200:
                            if provider == "pixellab" and status == 402:
                                raise self._credit_exhausted()
                            detail = response.read(500).decode("utf-8",errors="replace").strip()
                            raise ImageGenerationError(detail,status)
                        if provider == "retrodiffusion":
                            raw = response.read()
                            snippet = raw[:500].decode("utf-8",errors="replace").strip()
                            try:
                                result = json.loads(raw)
                            except ValueError as error:
                                raise ImageGenerationError(f"Invalid JSON: {snippet}",status) from error
                            if isinstance(result, dict) and result.get("error"):
                                raise ImageGenerationError(json.dumps(result["error"], ensure_ascii=False), status)
                            if not isinstance(result,dict) or not any(result.get(k) for k in ("base64_images","images","data")):
                                raise ImageGenerationError(f"Missing generated image: {snippet}",status)
                        else:
                            result = json.load(response)
                    break
                except HTTPError as error:
                    if provider != "cloudflare" or attempt or error.code not in (429, 502, 503):
                        raise
                    error.close()
                    sleep(10)
            item = result.get("image") or (result.get("base64_images") or result.get("images") or result.get("data") or [result])[0]
            if isinstance(item,str):
                item = {"url":item} if item.startswith(("https://","http://")) else {"base64":item}
            encoded = item.get("base64") or item.get("b64_json")
            if encoded:
                if encoded.startswith("data:"):
                    encoded = encoded.split(",", 1)[1]
                raw_bytes = base64.b64decode(encoded, validate=True)
            else:
                url = item["url"]
                if urlsplit(url).scheme not in ("http", "https"):
                    raise ValueError("Expected an HTTP(S) image URL")
                with urlopen(url, timeout=30) as response:
                    raw_bytes = response.read()
            try:
                with Image.open(io.BytesIO(raw_bytes)) as source:
                    image = source.convert("RGBA")
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
                snippet = raw_bytes[:200].decode("utf-8", errors="replace")
                raise ImageGenerationError(f"Invalid image response: {snippet!r}",status) from error
            target.parent.mkdir(parents=True, exist_ok=True)
            if scene:
                output = ImageOps.fit(image.convert("RGB"), (384, 216) if provider == "retrodiffusion" else (320, 180), method=Image.Resampling.NEAREST)
            elif provider == "pixellab" and image.getpixel((0,0))[3] == 0:
                output = frame_character(image)
            else:
                output = clean_sprite_background(image)
            output.save(target, format="PNG")
        except HTTPError as error:
            if provider == "pixellab" and error.code == 402:
                error.close()
                raise self._credit_exhausted() from error
            try:
                with error:
                    body = error.read() if provider == "retrodiffusion" else error.read(500)
                detail = body.decode("utf-8", errors="replace").strip()
                if provider == "retrodiffusion":
                    try:
                        detail = json.dumps(json.loads(detail), ensure_ascii=False)
                    except ValueError:
                        pass
            except (OSError, HTTPException) as read_error:
                detail = str(read_error)
            raise ImageGenerationError(f"HTTP {error.code}: {error.reason} {detail}".strip(),error.code) from error
        except (OSError, HTTPException, ValueError, TypeError, AttributeError, KeyError, IndexError) as error:
            raise ImageGenerationError(str(error),status) from error
        return relative.as_posix()
