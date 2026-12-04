import base64
import copy
from functools import partial
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from PIL import Image

from generator import generate as cli
from generator.labels import normalize_display
from generator.image_client import ImageClient, ImageGenerationError
from generator.generate import ARCHETYPES, generate
from generator.llm_client import APIError, LLMClient
from generator.metrics import summarize


@pytest.fixture(autouse=True)
def isolated_image_provider(monkeypatch,tmp_path):
    monkeypatch.setattr("generator.image_client._exhausted_retro_keys", set())
    monkeypatch.setattr("generator.image_client._exhausted_pixel_keys", set())
    monkeypatch.delenv("USE_PIXELLAB", raising=False)
    monkeypatch.setattr("generator.image_client.REPO_ROOT",tmp_path/"test-settings")
    monkeypatch.delenv("ENABLE_ANIMATED_SPRITES", raising=False)
    monkeypatch.setenv("RETRODIFFUSION_API_KEY", "")
    monkeypatch.setenv("IMAGE_PROVIDER", "auto")
    monkeypatch.setenv("PIXELLAB_API_KEY", "")


ARCADE = Path(__file__).resolve().parents[2] / "arcade"


def default(game):
    return json.loads((ARCADE / game / "source/default.json").read_text())


def run(tmp_path, responses, game="Feature-Classifier", level=1, previous=None):
    client = Mock(model="mock-model")
    client.complete.side_effect = responses
    log = tmp_path / "runs.jsonl"
    output = generate(client, game, "Overfitting", "Fallout", level, previous=previous, root=tmp_path, log=log)
    return output, json.loads(log.read_text().splitlines()[-1]), client


@pytest.mark.parametrize("game", ARCHETYPES)
def test_first_pass(tmp_path, game):
    cfg = default(game)
    path, record, client = run(tmp_path, ["```json\n" + json.dumps(cfg) + "\n```"], game)
    prompt = json.loads(client.complete.call_args.args[0][1]["content"])
    assert "$ref" not in json.dumps(prompt["config_schema"])
    assert "default" not in prompt and "levels" not in prompt
    assert set(prompt["config_schema"]["properties"]["mechanics"]["properties"]) >= cfg["mechanics"].keys()
    assert sum(len(m["content"].encode()) for m in client.complete.call_args.args[0]) < 3500
    saved = json.loads(path.read_text())
    if game == "Signal-Sorter":
        for key in "emitterLabel coreALabel coreBLabel sinkLabel lowLabel highLabel lowColor highColor".split():
            assert saved["theme"].pop(key)
    assert saved.pop("environment")["platform"]
    assert saved.pop("titleScreen")["catchyTitle"]
    assert saved.pop("levels") == [1]
    normalize_display(cfg)
    assert saved == cfg
    assert record["passed"] and record["first_pass_success"]
    assert record["attempts"] == 1
    assert json.loads(path.with_suffix(".meta.json").read_text())["model"] == "mock-model"


def test_validator_error_is_returned_verbatim(tmp_path):
    cfg = default("Feature-Classifier")
    bad = copy.deepcopy(cfg)
    bad["theme"]["title"] = 42
    path, row, client = run(tmp_path, [json.dumps(bad), json.dumps(cfg)])
    repair = json.loads(client.complete.call_args.args[0][1]["content"])["validation_error"]
    assert "schema_validation_error:\nFAIL" not in repair  # validator prints raw error lines
    assert "42 is not of type 'string'" in repair
    assert path and row["attempts"] == 2 and not row["first_pass_success"]
    assert row["failure_categories"] == ["schema_validation_error"]


def test_retry_cap(tmp_path):
    path, row, client = run(tmp_path, ["{", APIError("offline"), '{"archetype":"invalid"}'])
    assert path and row["passed"] and not row["first_pass_success"]
    assert row["attempts"] == client.complete.call_count == 3
    assert row["failure_categories"] == ["json_parse_error","api_error","schema_validation_error"]
    assert row["api_errors"] == [{"attempt": 2, "message": "offline"}]
    assert "Level 1 response failed validation ($.archetype:" in row["fallback_reason"]


def test_pair(tmp_path):
    cfg = default("Search-Desk")
    first, _, _ = run(tmp_path, [json.dumps(cfg)], "Search-Desk")
    cfg["theme"]["environment"]["layout"]="forest-edge"
    cfg["mechanics"]["order"].append(1)
    second, row, client = run(tmp_path, [json.dumps(cfg)], "Search-Desk", 2, first)
    assert row["is_regeneration"]
    assert json.loads(client.complete.call_args.args[0][1]["content"])["current_game"]["title"] == json.loads(first.read_text())["theme"]["title"]
    assert json.loads(second.with_suffix(".meta.json").read_text())["source_level1_file"] == str(first.relative_to(tmp_path))


def test_metrics(tmp_path):
    rows = [dict(passed=p, first_pass_success=p and a==1, attempts=a, is_regeneration=r,
                 level=2 if r else 1, failure_categories=f)
            for p,a,r,f in [(True,1,False,[]),(True,2,True,["schema_validation_error"]),
                             (False,3,True,["json_parse_error","api_error","api_error"])]]
    expected = ["33.3%", "1.50", 2, "66.7%", "50.0%", 1, 1, 2]
    assert list(summarize(rows).values()) == expected
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)))
    table = subprocess.check_output([sys.executable, "-m", "generator.metrics", "--log", str(path)], text=True)
    for name, value in summarize(rows).items():
        assert f"| {name} | {value} |" in table


@pytest.mark.parametrize("level,size,bias,count", [(2, 8, .8, 3), (3, 12, .6, 4)])
def test_classifier_advanced_tiers(tmp_path, level, size, bias, count):
    cfg = default("Feature-Classifier")
    m = cfg["mechanics"]
    m["features"].append({"name":"size", "values":["small","large"], "role":"noise"})
    cfg["theme"]["featureLabels"].update(size="Badge", small="Brass", large="Silver")
    m["training_pool"].update(size=size, bias_strength=bias)
    template = m["curveballs"][0]
    m["curveballs"] = [dict(template,id=str(i),item=dict(template["item"],size="small")) for i in range(count)]
    path, row, _ = run(tmp_path, [json.dumps(cfg)], level=level)
    assert path and row["passed"]

@pytest.mark.parametrize("base", [None, "http://localhost:3001", "http://localhost:3001/",
                                  "http://localhost:3001/v1", "http://localhost:3001/v1///"])
def test_gateway_request(monkeypatch, base):
    if base is None:
        monkeypatch.delenv("LLM_BASE_URL", raising=False)
    else:
        monkeypatch.setenv("LLM_BASE_URL", base)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    response = Mock(status_code=200)
    response.json.return_value = {"choices":[{"message":{"content":"ok"}}]}
    send = Mock(return_value=response)
    monkeypatch.setattr("generator.llm_client.requests.post", send)
    assert LLMClient().complete([]) == "ok"
    assert send.call_args.args[0] == "http://localhost:3001/v1/chat/completions"
    args = send.call_args.kwargs
    assert args["timeout"] == 25
    assert args["headers"]["Authorization"] == "Bearer test-key"
    assert args["headers"]["User-Agent"] == "ur2phd-generator/1.0"
    assert args["json"]["model"] == "auto" and args["json"]["max_tokens"] == 4096
    assert args["json"]["temperature"] == 0.4


@pytest.mark.parametrize("status", [502, 503])
def test_gateway_error_body(monkeypatch, status):
    send = Mock(return_value=Mock(status_code=status,reason="busy",content=b" provider unavailable "))
    monkeypatch.setattr("generator.llm_client.requests.post", send)
    pause = Mock()
    monkeypatch.setattr("generator.llm_client.sleep", pause)
    with pytest.raises(APIError, match=f"HTTP {status}.*provider unavailable$"):
        LLMClient().complete([])
    assert send.call_count == 2
    pause.assert_called_once_with(1.5)


@pytest.mark.parametrize("game", ARCHETYPES)
def test_bundle_timeout_still_builds_three_valid_tiers(tmp_path, monkeypatch, game):
    from requests.exceptions import ReadTimeout
    send = Mock(side_effect=ReadTimeout("The read operation timed out"))
    monkeypatch.setattr("generator.llm_client.requests.post", send)
    monkeypatch.setattr("generator.llm_client.sleep", Mock())
    opts = dict(bundle={}, root=tmp_path, log=tmp_path/"log", raise_on_failure=True)
    client = LLMClient()
    first = generate(client,game,"Science","Forest",1,**opts)
    paths = [first] + [generate(client,game,"Science","Forest",n,previous=first,**opts) for n in (2,3)]
    assert send.call_count == 1
    assert send.call_args.kwargs["json"]["response_format"] == {"type":"json_object"}
    assert send.call_args.kwargs["json"]["max_tokens"] == 4096
    assert send.call_args.kwargs["json"]["temperature"] == 0.4
    assert len({json.loads(p.read_text())["theme"]["environment"]["layout"] for p in paths}) == 1


def test_partial_bundle_uses_one_completion(tmp_path):
    client = Mock(model="test")
    client.complete.return_value = '{"level1":{"theme":{"title":"Forest detective"}},"level2":{"theme":{"title":"Forest echoes","hint":"Read the echoes"}},"level3":'
    opts = dict(bundle={}, root=tmp_path, log=tmp_path/"log", raise_on_failure=True)
    args = client,"Feature-Classifier","Science","Forest"
    first = generate(*args,1,**opts)
    for n in (2,3):
        path = generate(*args,n,previous=first,**opts)
        if n == 2:
            theme = json.loads(path.read_text())["theme"]
            assert theme["title"] == "Forest Detective" and theme["hint"] == "Read the echoes"
    assert json.loads(first.read_text())["theme"]["title"] == "Forest Detective"
    client.complete.assert_called_once()


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/ZQAAAABJRU5ErkJggg==")


def image_response(item):
    return BytesIO(json.dumps({"data": [item]}).encode())


@pytest.mark.parametrize("via_url", [False, True])
def test_image_endpoint(tmp_path, monkeypatch, via_url):
    if via_url:
        monkeypatch.delenv("PIXELLAB_API_KEY", raising=False)
    for name in ("IMAGE_BASE_URL", "IMAGE_API_KEY", "IMAGE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:3001/")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    url = "https://images.example/icon.png"
    responses = ([image_response({"url": url}), BytesIO(PNG)] if via_url else
                 [image_response({"b64_json": base64.b64encode(PNG).decode()})])
    send = Mock(side_effect=responses)
    monkeypatch.setattr("generator.image_client.urlopen", send)
    asset = ImageClient().generate("friendly alien", tmp_path, "test", "class0")
    assert asset == "assets/test_class0.png"
    assert Image.open(tmp_path / asset).format == "PNG"
    request = send.call_args_list[0].args[0]
    assert request.full_url == "http://localhost:3001/v1/images/generations"
    assert request.get_header("Authorization") == "Bearer test-key"
    assert request.get_header("User-agent") == "ur2phd-generator/1.0"
    assert json.loads(request.data) == dict(model="@cf/black-forest-labs/flux-1-schnell", prompt="16-bit top-down RPG pixel art, crisp pixel grid, flat shading, no anti-aliasing. friendly alien", size="512x512",
                                            n=1, response_format="b64_json")
    if via_url:
        assert send.call_args.args[0] == url


@pytest.mark.parametrize("failure", [False, True])
def test_sprite_cli_pair(tmp_path, monkeypatch, failure, capsys):
    cfg = default("Search-Desk")
    cfg["theme"]["sprites"] = {"class0_prompt": "calendar", "class1_prompt": "gallery"}
    first = json.dumps(cfg)
    cfg["theme"]["environment"]["layout"]="forest-edge"
    cfg["mechanics"]["order"].append(1)
    text = Mock(model="test", complete=Mock(side_effect=[first, json.dumps(cfg)]))
    monkeypatch.setattr(cli, "LLMClient", lambda: text)
    ok = {"b64_json": base64.b64encode(PNG).decode()}
    error = HTTPError("http://localhost:3001", 500, "Unavailable", {}, BytesIO(b"provider busy"))
    responses = [image_response(ok), error if failure else image_response(ok)]
    send = Mock(side_effect=responses)
    monkeypatch.setattr("generator.image_client.urlopen", send)
    log = tmp_path / "runs.jsonl"
    monkeypatch.setattr(cli, "generate", partial(generate, root=tmp_path, log=log))
    args = ["generate", "--archetype", "Search-Desk", "--theme", "library", "--topic", "search",
            "--generate-sprites"]
    monkeypatch.setattr(sys, "argv", args if failure else args + ["--regenerate-level", "2"])
    assert cli.main() == 0
    directory = tmp_path / "generated/Search-Desk"
    first_path, = directory.glob("*_L1.json")
    theme = json.loads(first_path.read_text())["theme"]
    assert send.call_count == 2
    assert "class0_prompt" in str(json.loads(text.complete.call_args.args[0][1]["content"])["constraints"])
    if failure:
        assert "class0Sprite" in theme and "class1Sprite" not in theme
        assert "backgroundSprite" not in theme
        assert "provider busy" in capsys.readouterr().err
        for path in [first_path.with_suffix(".meta.json"), log]:
            assert "provider busy" in json.loads(path.read_text())["sprite_error"]
    else:
        second_path, = directory.glob("*_L2.json")
        second_theme = json.loads(second_path.read_text())["theme"]
        assert theme["sprites"] == second_theme["sprites"]
        assert "backgroundSprite" not in theme and "backgroundSprite" not in second_theme
        for slot in ("class0_asset", "class1_asset"):
            assert Image.open(directory / theme["sprites"][slot]).mode == "RGBA"


def test_malformed_image_response(tmp_path, monkeypatch):
    monkeypatch.setattr("generator.image_client.urlopen", Mock(return_value=image_response({"b64_json": "%"})))
    with pytest.raises(ImageGenerationError):
        ImageClient().generate("entity", tmp_path, "test", "class0")

@pytest.mark.parametrize("image_format", ["JPEG", "WEBP"])
def test_image_conversion_after_retry(tmp_path, monkeypatch, image_format):
    buffer = BytesIO()
    Image.new("RGB", (4, 3), "red").save(buffer, format=image_format)
    busy = HTTPError("http://localhost", 503, "Unavailable", {}, BytesIO(b"busy"))
    response = image_response({"b64_json": base64.b64encode(buffer.getvalue()).decode()})
    send = Mock(side_effect=[busy, response])
    pause = Mock()
    monkeypatch.setattr("generator.image_client.urlopen", send)
    monkeypatch.setattr("generator.image_client.sleep", pause)
    asset = ImageClient().generate("entity", tmp_path, "retry", "class0")
    pause.assert_called_once_with(10)
    assert send.call_count == 2
    with Image.open(tmp_path / asset) as image:
        assert (image.format, image.mode, image.size) == ("PNG", "RGBA", (128, 128))

def test_cutout_keys_enclosed_gradient_and_keeps_character_colors():
    from generator.image_client import cutout
    image = Image.new("RGBA", (20, 20), "#ececec")
    image.paste("white", (0, 0, 10, 20))
    image.paste("#cc2277", (5, 5, 15, 15))
    image.paste("#f5f5f5", (8, 8, 12, 12))
    result = cutout(image)
    assert result.size == (128, 128)
    assert result.getpixel((0, 0))[3] == 0
    assert result.getchannel("A").getbbox() == (18, 24, 110, 116)
    assert result.getpixel((64, 70))[3] == 0
    assert result.getpixel((30, 35))[:3] == (204, 34, 119)
    assert any(0 < alpha < 255 for _, alpha in result.getchannel("A").getcolors())


def test_character_prompt_perspective():
    from generator.prompts import build_messages
    messages = build_messages(ARCADE/"Alert-Dial/source", "Alert-Dial", "Risk", "Market", 1, None, True)
    rules = json.loads(messages[1]["content"])["constraints"]
    assert any("Preserve its natural anatomy" in rule and
               "only for actual humanoids" in rule and
               "no floor, no shadow, no frame, no text" in rule for rule in rules)


@pytest.mark.parametrize("recover", [True, False])
def test_chat_refine_post_repairs_setting(tmp_path, monkeypatch, recover):
    from email.message import Message
    from studio import server
    game = "Claim-Inspector"
    path = "/arcade/Claim-Inspector/source/default.json"
    cfg = default(game)
    local = tmp_path/path[1:]
    local.parent.mkdir(parents=True)
    local.write_text(json.dumps(cfg))
    cfg["theme"]["setting"] = "Compare the speakeasy ledger with the witness account."
    client = Mock(model="test")
    invalid = json.dumps({"archetype": "invalid"})
    client.complete.return_value = json.dumps(cfg) if recover else invalid
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "catalog", lambda: [dict(game=game, levels={1:path})])
    monkeypatch.setattr(server, "LLMClient", lambda: client)
    body = json.dumps(dict(game=game,path=path,message="Use a 1920s speakeasy")).encode()
    handler = object.__new__(server.Handler)
    handler.path = "api/chat-refine" if recover else "/api/chat-refine"
    handler.headers = Message()
    for k,v in {"Content-Type":"application/json","Content-Length":str(len(body)),"Host":"localhost:8000"}.items():
        handler.headers[k] = v
    handler.rfile = BytesIO(body)
    handler.respond = Mock()
    handler.do_POST()
    status, result = handler.respond.call_args.args
    assert status == 200 and result["ok"]
    client.complete.assert_called_once()
    assert result["config"]["environment"]["sceneType"] == "noir_street"
    assert json.loads((tmp_path/result["config_path"][1:]).read_text()) == result["config"]
    if recover:
        assert {key:result["config"][key] for key in cfg} == cfg
    else:
        assert "failed validation" in result["message"]


def test_dynamic_feature_names(tmp_path):
    text = json.dumps(default("Feature-Classifier")).replace('"core"', '"wavelength"')
    cfg = json.loads(text)
    path, _, _ = run(tmp_path, [text])
    assert path
    del cfg["theme"]["featureLabels"]["wavelength"]
    assert "Missing display label" in cli.validate(ARCADE / "Feature-Classifier/source",
                                                   "Feature-Classifier", cfg, 1)

def test_station_tutorial_validates():
    game = "Feature-Classifier"
    cfg = default(game)
    assert cfg["theme"]["title"] == "Orbital Station: Core Hull Signal vs. Surface Static"
    assert cli.validate(ARCADE/game/"source", game, cfg, 1) is None


@pytest.mark.parametrize("game", ARCHETYPES)
def test_world_defaults_and_shipped_maps(tmp_path, game):
    source = ARCADE / game / "source"
    for level in (1, 2, 3):
        cfg = cli.tier_default(source, level)
        assert cli.geometry_error(cfg["world_physics"]) is None
        assert cli.validate(source, game, cfg, level) is None
    cfg = default(game)
    del cfg["world_physics"]
    client = Mock(model="test")
    client.complete.return_value = json.dumps(cfg)
    path = generate(client, game, "Classification", "Snowy mountain", 1, root=tmp_path, log=tmp_path/"log")
    world = json.loads(path.read_text())["world_physics"]
    assert world == cli.default_world(cfg,1,"Snowy mountain")
    assert world["surface"]["type"] == "snow"
    assert world["surface"]["trailStyle"] == "footprints"


@pytest.mark.parametrize("patch,reason", [
    ({"x":.04, "w":.19}, "fit inside"),
    ({"x":.24, "y":.48}, "walking clearance"),
    ({"x":.5, "y":.36, "w":.035, "h":.035}, "lane clear"),
    ({"kind":""}, "not valid"),
])
def test_invalid_world_footprints(patch, reason):
    cfg = default("Feature-Classifier")
    cfg["world_physics"]["obstacles"][0].update(patch)
    assert reason in cli.validate(ARCADE/"Feature-Classifier/source","Feature-Classifier",cfg,1)


@pytest.mark.parametrize("echo_full_config", [True, False])
def test_chat_refine_applies_world_edits_to_existing_tiers(tmp_path, monkeypatch, echo_full_config):
    from studio import server
    game = "Claim-Inspector"
    group, originals = {}, {}
    for n in (1,2,3):
        original = cli.tier_default(ARCADE/game/"source",n)
        original["theme"]["title"] = f"Corral {n}"
        original["mechanics"]["answers"].reverse()
        group[n] = f"/generated/{game}/saved_L{n}.json"
        path = tmp_path/group[n][1:]
        path.parent.mkdir(parents=True,exist_ok=True)
        path.with_suffix(".png").write_bytes(PNG)
        original["theme"]["backgroundImage"] = path.with_suffix(".png").name
        path.write_text(json.dumps(original))
        originals[n] = original
    pillars = [dict(o,kind="pillar") for o in originals[2]["world_physics"]["obstacles"]]
    patch = {"surface":{"type":"snow"}, "obstacles":pillars,
             "structures":{k:{"style":"wooden corral"} for k in ("leftTarget","rightTarget")}}
    client = Mock(model="test")
    anchor = {"world_physics":patch}
    if echo_full_config:
        anchor = cli.merge(originals[2],anchor)
    client.complete.return_value = json.dumps({"level2":anchor,
                                               "level3":{"world_physics":{"surface":{"speedMultiplier":1.28}}}})
    monkeypatch.setattr(server,"ROOT",tmp_path)
    monkeypatch.setattr(server,"catalog",lambda:[dict(game=game,levels=group)])
    monkeypatch.setattr(server,"LLMClient",lambda:client)
    response = server.operation("/api/chat-refine", dict(game=game,path=group[2], sprites=False,
                                message="Give all tiers slippery ice, stone pillars and wooden corral gates"))
    for n, url in response["levels"].items():
        path = tmp_path/url.lstrip("/")
        cfg = json.loads(path.read_text())
        world = cfg["world_physics"]
        assert world["surface"]["type"] == "snow" and world["surface"]["drag"] == .98
        assert world["surface"]["speedMultiplier"] == (1.28 if n==3 else 1.16)
        assert world["obstacles"] == pillars
        assert all(world["structures"][side]["style"]=="wooden corral" for side in ("leftTarget","rightTarget"))
        assert cfg["mechanics"] == originals[n]["mechanics"]
        assert cfg["theme"]["title"] == originals[n]["theme"]["title"]
        assert "backgroundSprite" not in cfg["theme"] and cfg["environment"]["platform"]
    client.complete.assert_called_once()


def test_classifier_custom_names_values_and_narration_on_every_tier(tmp_path):
    client = Mock(model="test")
    identity = {"title":"Orchard Inspection", "class0":{"name":"Apple"},
                "class1":{"name":"Pear"}, "trueFeature":{"name":"Stem","values":["Forked","Single"]},
                "spuriousFeatures":[{"name":"Crate Paint","values":["Ochre","Indigo"]}]}
    client.complete.return_value = json.dumps({"level1":{"theme":identity},
                                               "level2":cli.tier_default(ARCADE/"Feature-Classifier/source",2)})
    opts = dict(bundle={},root=tmp_path,log=tmp_path/"log",raise_on_failure=True)
    args = client,"Feature-Classifier","Classification","Orchard"
    first = generate(*args,1,**opts)
    for n in (1,2,3):
        path = first if n==1 else generate(*args,n,previous=first,**opts)
        theme = json.loads(path.read_text())["theme"]
        assert all(theme[k]==v for k,v in identity.items())
        assert theme["options"] == ["Apple","Pear"]
        assert set(("Forked","Single","Stem","Ochre","Indigo","Crate Paint")) <= set(theme["featureLabels"].values())
        text = json.dumps(theme).lower()
        assert all(stock not in text for stock in ("crew","android","circular seal","serrated seal","hull seal"))
        assert all(word in theme["hint"] for word in ("Forked","Single","Apple","Pear","Crate Paint"))
    client.complete.assert_called_once()


def test_dotenv_and_gateway_auth(tmp_path, monkeypatch):
    from studio import server
    from urllib.error import URLError
    monkeypatch.setenv("LLM_MODEL", "from-shell")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    env = tmp_path/".env"
    env.write_text('LLM_MODEL=auto\nLLM_BASE_URL=http://localhost:3001/\nexport LLM_API_KEY="test key"\n')
    server.load_env(env)
    probe = Mock(side_effect=HTTPError("test",401,"Unauthorized",{},BytesIO()))
    monkeypatch.setattr(server,"urlopen",probe)
    health = server.gateway_status()
    assert health["online"] and health["auth_required"] and health["model"] == "from-shell"
    req = probe.call_args.args[0]
    assert req.full_url == "http://localhost:3001/v1/models"
    assert req.get_header("Authorization") == "Bearer test key"
    monkeypatch.delenv("LLM_API_KEY")
    probe.side_effect = None
    from contextlib import nullcontext
    probe.return_value = nullcontext(Mock(status=200))
    assert server.gateway_status()["online"]
    assert not probe.call_args.args[0].has_header("Authorization")
    probe.side_effect = URLError("offline")
    assert not server.gateway_status()["online"]


def test_cutout_starts_at_every_border():
    from generator.image_client import cutout
    # A foreground rail splits the near-background field into disconnected regions.
    image = Image.new("RGBA", (16,16), (185,185,185,255))
    image.paste("#335577",(4,0,6,16))
    image.paste("#335577",(10,0,12,16))
    image.paste((210,200,205,255),(6,0,10,16))
    result = cutout(image)
    assert result.getpixel((64,70))[3] == 0
    assert result.getchannel("A").getbbox() == (41,24,87,116)

@pytest.mark.parametrize("slot", ["class0", "class1", "backgroundSprite"])
def test_pixflux_routes_native_art(tmp_path, monkeypatch, slot):
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY", "pixel-test")
    monkeypatch.setenv("PIXELLAB_BASE_URL", "https://pixflux.example/v1/")
    monkeypatch.setenv("IMAGE_API_KEY", "separate-gateway-key")
    scene = slot == "backgroundSprite"
    expected = (320,180) if scene else (128,128)
    art = Image.new("RGBA", expected, "white" if scene else (0,0,0,0))
    art.paste("white", (32,24,96,116))
    buffer = BytesIO()
    art.save(buffer,format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode()
    send = Mock(return_value=BytesIO(json.dumps({"image":{"type":"base64","base64":"data:image/png;base64,"+encoded}}).encode()))
    monkeypatch.setattr("generator.image_client.urlopen",send)
    asset = ImageClient().generate("bioluminescent jellyfish with a translucent bell",tmp_path,"orbital",slot)
    request = send.call_args.args[0]
    payload = json.loads(request.data)
    assert request.full_url == "https://pixflux.example/v1/generate-image-pixflux"
    assert request.get_header("Authorization") == "Bearer pixel-test"
    assert payload["no_background"] is (not scene)
    assert payload["image_size"] == dict(width=expected[0],height=expected[1])
    with Image.open(tmp_path/asset) as saved:
        assert saved.size == expected
        if not scene:
            assert payload["description"] == "bioluminescent jellyfish with a translucent bell"
            assert saved.getpixel((64,64)) == (255,255,255,255)
            assert saved.getpixel((0,0))[3] == 0


def test_llm_cannot_supply_unowned_background_path(tmp_path):
    cfg = default("Feature-Classifier")
    cfg["theme"]["backgroundSprite"] = "assets/invented.png"
    del cfg["theme"]["environment"]
    corrected = default("Feature-Classifier")
    corrected["theme"]["backgroundSprite"] = "assets/invented.png"
    path,row,_ = run(tmp_path,[json.dumps(cfg),json.dumps(corrected)])
    assert row["attempts"] == 1
    theme = json.loads(path.read_text())["theme"]
    assert "backgroundSprite" not in theme and theme["environment"]["setting_name"]


def test_optional_characters_use_procedural_scene(tmp_path, monkeypatch):
    config = default("Alert-Dial")
    config["theme"]["sprites"] = dict(class0_prompt="crew", class1_prompt="android")
    client = Mock(provider_errors=[],providers={})
    client.generate.side_effect = ["assets/a.png", "assets/b.png"]
    monkeypatch.setattr(cli, "ImageClient", lambda: client)
    warning = cli.attach_sprites(config, None, ARCADE/"Alert-Dial/source", "Alert-Dial", 1, tmp_path, "test")
    assert warning is None and client.generate.call_count == 2
    assert config["theme"]["sprites"]["class1_asset"] == "assets/b.png"
    assert config["theme"]["environment"]["floor_style"] == "asphalt"
    assert "backgroundSprite" not in config["theme"]


@pytest.mark.parametrize("background", ["#080808", "#f4f4f4"])
def test_cleanup_keys_dominant_border_and_enclosed_neutral_pocket(background):
    from generator.image_client import clean_sprite_background
    image = Image.new("RGBA", (24, 24), background)
    image.putpixel((0, 0), (20, 110, 40, 255))  # The corner alone is a poor color key.
    image.paste("#da3249", (4, 4, 20, 20))
    image.paste(background, (8, 8, 16, 16))
    result = clean_sprite_background(image)
    assert result.size == (128, 128)
    assert result.getpixel((0, 0))[3] == result.getpixel((73, 80))[3] == 0
    r, g, b, alpha = result.getpixel((90, 102))
    assert (r, g, b) == (218, 50, 73) and alpha >= 250


@pytest.mark.parametrize("game", ["Alert-Dial", "Claim-Inspector"])
def test_generate_class_sprites_for_arena_games(tmp_path, monkeypatch, game):
    text = Mock(model="mock")
    text.complete.return_value = json.dumps(default(game))
    images = Mock(provider_errors=[],providers={})
    def draw(_, directory, stem, slot):
        asset = Path("assets") / f"{slot}.png"
        (directory / asset.parent).mkdir(exist_ok=True)
        (directory / asset).write_bytes(PNG)
        return asset.as_posix()
    images.generate.side_effect = draw
    monkeypatch.setattr(cli, "ImageClient", lambda: images)
    path = generate(text, game, "Activity", "Archive", 1, root=tmp_path, log=tmp_path/"log",
                    generate_sprites=True)
    theme = json.loads(path.read_text())["theme"]
    assert [call.args[-1] for call in images.generate.call_args_list] == ["class0","class1"]
    for i in range(2):
        assert theme[f"class{i}Sprite"] == theme["sprites"][f"class{i}_asset"] == f"assets/class{i}.png"
        assert theme["options"][i] in images.generate.call_args_list[i].args[0]


def test_generator_repairs_missing_and_unknown_layouts(tmp_path):
    correct = default("Feature-Classifier")
    old = copy.deepcopy(correct)
    del old["theme"]["environment"]["layout"]
    assert cli.validate(ARCADE/"Feature-Classifier/source", "Feature-Classifier", old, 1) is None
    invalid = copy.deepcopy(correct)
    invalid["theme"]["environment"]["layout"] = "invalid"
    path, record, _ = run(tmp_path, map(json.dumps, [old, invalid, correct]))
    assert path and record["attempts"] == 3
    saved = json.loads(path.read_text())
    normalize_display(correct)
    assert {k:saved[k] for k in correct} == correct


def test_signal_sorter_rejects_ambiguous_wave_and_wrong_tier_size():
    game = "Signal-Sorter"
    source = ARCADE/game/"source"
    for tier,name in enumerate(("default","level2","level3"),1):
        config = json.loads((source/(name+".json")).read_text())
        assert cli.validate(source,game,config,tier) is None
    config["mechanics"]["samples"] = [0]*9
    assert "low and high" in cli.validate(source,game,config,3)
    config["mechanics"]["samples"] = [1,0,1]
    assert "9 entries" in cli.validate(source,game,config,3)


@pytest.mark.parametrize("game", ARCHETYPES)
def test_three_architectural_layouts(game):
    source = ARCADE/game/"source"
    environments = [json.loads((source/name).read_text())["theme"]["environment"]
                    for name in ("default.json","level2.json","level3.json")]
    assert len({e["layout"] for e in environments}) == 3
    assert len({e["setting_name"] for e in environments}) == 3


def test_slow_images_leave_playable_config(tmp_path, monkeypatch):
    monkeypatch.setattr("generator.image_client.urlopen", Mock(side_effect=TimeoutError("provider timed out")))
    text = Mock(model="mock")
    text.complete.return_value=json.dumps(default("Feature-Classifier"))
    path=generate(text,"Feature-Classifier","Labels","Forest",1,root=tmp_path,log=tmp_path/"log",generate_sprites=True)
    theme=json.loads(path.read_text())["theme"]
    assert "sprites" not in theme and theme["environment"]["layout"]
    assert "provider timed out" in json.loads(path.with_suffix(".meta.json").read_text())["sprite_error"]


@pytest.mark.parametrize("format",["image","data","url"])
def test_pixflux_payload_formats_and_timeout(tmp_path,monkeypatch,format):
    encoded=base64.b64encode(PNG).decode()
    payload={"image":{"base64":encoded}} if format=="image" else {"data":[{"b64_json":encoded}]}
    if format=="url":
        payload={"url":"https://images.example/scene.png"}
    send=Mock(side_effect=[BytesIO(json.dumps(payload).encode()),BytesIO(PNG)])
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY","test")
    monkeypatch.setattr("generator.image_client.urlopen",send)
    asset=ImageClient().generate("A forest",tmp_path,"tier3","backgroundSprite")
    assert Image.open(tmp_path/asset).size==(320,180)
    assert all(call.kwargs["timeout"]==30 for call in send.call_args_list)


def test_classifier_cue_names_follow_roles_across_tiers():
    original=default("Feature-Classifier")
    config=json.loads((ARCADE/"Feature-Classifier/source/level2.json").read_text())
    feature=next(f for f in config["mechanics"]["features"] if f["role"]=="spurious")
    feature["name"]="color"
    feature["values"]=["blue","yellow"]
    config["theme"]["featureLabels"]={}
    cli.inherit_classifier_labels(config,original)
    labels=config["theme"]["featureLabels"]
    assert [labels[k] for k in ("color","blue","yellow")]==["Surface static","Quiet radio","Loud static"]


def test_third_tier_inherits_noise_labels_introduced_in_second_tier(tmp_path):
    source = ARCADE / "Feature-Classifier/source"
    first, _, _ = run(tmp_path, [(source / "default.json").read_text()])
    second = json.loads((source / "level2.json").read_text())
    noise = next(f for f in second["mechanics"]["features"] if f["role"] == "noise")
    second["theme"]["featureLabels"][noise["name"]] = "Forest echo"
    run(tmp_path, [json.dumps(second)], level=2, previous=first)
    response = json.loads((source / "level3.json").read_text())
    del response["theme"]["featureLabels"]
    for case in response["mechanics"]["curveballs"]:
        case["expected_model_failure"] = not case["expected_model_failure"]
    third, record, _ = run(tmp_path, [json.dumps(response)], level=3, previous=first)
    assert record["first_pass_success"]
    config = json.loads(third.read_text())
    noise = next(f for f in config["mechanics"]["features"] if f["role"] == "noise")
    assert config["theme"]["featureLabels"][noise["name"]] == "Forest Echo"


def animation_frame(color):
    buffer = BytesIO()
    Image.new("RGBA", (64, 64), color).save(buffer, format="PNG")
    return {"type": "base64", "base64": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()}


@pytest.mark.parametrize("enable_via_env", [True, False])
def test_animation_sheet_and_static_fallback(tmp_path, monkeypatch, enable_via_env):
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY", "test-key")
    monkeypatch.setenv("ENABLE_ANIMATED_SPRITES", str(enable_via_env).lower())
    text = Mock(model="mock")
    text.complete.return_value = json.dumps(default("Feature-Classifier"))
    colors = [(n, 40, 70, 255) for n in (10, 20, 30, 40)]
    frames = [animation_frame(color) for color in colors]
    def static():
        return BytesIO(json.dumps({"image": {"base64": base64.b64encode(PNG).decode()}}).encode())
    send = Mock(side_effect=[static(), BytesIO(json.dumps({"images": frames}).encode()), static(),
                             TimeoutError("animation timed out"), static()])
    monkeypatch.setattr("generator.image_client.urlopen", send)
    output = generate(text, "Feature-Classifier", "Training", "Forest", 1, root=tmp_path, log=tmp_path/"log",
                      generate_sprites=enable_via_env, animated_sprites=None if enable_via_env else True)
    requests = [call for call in send.call_args_list if call.args[0].full_url.endswith("/animate-with-text")]
    assert len(requests) == 2
    for call in requests:
        request = call.args[0]
        assert call.kwargs["timeout"] == 20
        assert request.get_header("Authorization") == "Bearer test-key"
        payload = json.loads(request.data)
        assert payload["n_frames"] == 4 and payload["image_size"] == {"width": 64, "height": 64}
        with Image.open(BytesIO(base64.b64decode(payload["reference_image"]["base64"]))) as reference:
            assert reference.size == (64, 64)
    theme = json.loads(output.read_text())["theme"]
    assert theme["class0Sprite"] == theme["sprites"]["class0_asset"]
    assert theme["class0Sprite"].endswith("_class0_anim.png")
    with Image.open(output.parent/theme["class0Sprite"]) as sheet:
        assert sheet.size == (512, 128)
        assert [sheet.getpixel((i*128, 0)) for i in range(4)] == colors
    assert theme["class1Sprite"].endswith("_class1.png")
    with Image.open(output.parent/theme["class1Sprite"]) as static_image:
        assert static_image.size == (128, 128)
    assert "animation timed out" in json.loads(output.with_suffix(".meta.json").read_text())["sprite_error"]


def test_incomplete_animation_keeps_static_reference(tmp_path, monkeypatch):
    path = tmp_path/"class0.png"
    path.write_bytes(PNG)
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY", "test")
    send = Mock(return_value=BytesIO(b'{"images":[]}'))
    monkeypatch.setattr("generator.image_client.urlopen", send)
    with pytest.raises(ImageGenerationError, match="four frames"):
        ImageClient().animate(tmp_path, path.name, "Character")
    assert path.read_bytes() == PNG and not (tmp_path/"class0_anim.png").exists()


@pytest.mark.parametrize("slot,size,style", [
    ("class0", (128,128), "rd_fast__game_asset"),
    ("backgroundSprite", (384,216), "rd_plus__environment"),
])
@pytest.mark.parametrize("field", ["base64_images", "images", "data"])
def test_retro_first_and_png_dimensions(tmp_path, monkeypatch, slot, size, style, field):
    monkeypatch.setenv("RETRODIFFUSION_API_KEY", "retro-test")
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY", "pixel-test")
    encoded = base64.b64encode(PNG).decode()
    item = {"b64_json":encoded} if field == "data" else encoded
    send = Mock(return_value=BytesIO(json.dumps({field:[item]}).encode()))
    monkeypatch.setattr("generator.image_client.urlopen", send)
    client = ImageClient()
    asset = client.generate("Forest scout",tmp_path,"forest",slot)
    send.assert_called_once()
    request = send.call_args.args[0]
    assert request.full_url == "https://api.retrodiffusion.ai/v1/inferences"
    assert request.get_header("X-rd-token") == "retro-test"
    assert request.get_header("Authorization") is None
    payload = json.loads(request.data)
    assert (payload["width"],payload["height"]) == size
    assert payload["prompt_style"] == style and payload["num_images"] == 1
    assert "remove_bg" not in payload
    with Image.open(tmp_path/asset) as image:
        assert image.format == "PNG" and image.size == size
    assert client.providers[slot] == "retrodiffusion"


@pytest.mark.parametrize("failure", [402,429,"timeout","malformed"])
def test_retro_failure_falls_through_to_pixellab(tmp_path, monkeypatch, failure, caplog):
    monkeypatch.setenv("RETRODIFFUSION_API_KEY","retro-test")
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY","pixel-test")
    if isinstance(failure,int):
        failed = HTTPError("retro",failure,"busy",{},BytesIO(b"unavailable"))
    else:
        failed = TimeoutError("timeout") if failure=="timeout" else BytesIO(b'{"images":[]}')
    encoded=base64.b64encode(PNG).decode()
    send=Mock(side_effect=[failed,BytesIO(json.dumps({"image":{"base64":encoded}}).encode())])
    monkeypatch.setattr("generator.image_client.urlopen",send)
    client=ImageClient()
    assert client.generate("scout",tmp_path,"run","class1").endswith("_class1.png")
    retry=send.call_args.args[0]
    assert retry.full_url.endswith("/generate-image-pixflux") and retry.get_header("X-rd-token") is None
    assert client.providers["class1"]=="pixellab" and "retrodiffusion" in caplog.text
    if isinstance(failure,int):
        assert f"[image_client] retrodiffusion failed (status={failure})" in caplog.text
        assert "unavailable -> falling back to pixellab" in caplog.text


@pytest.mark.parametrize("gateway_fails", [False,True])
def test_all_assets_follow_waterfall_and_log_sources(tmp_path,monkeypatch,gateway_fails):
    monkeypatch.setenv("RETRODIFFUSION_API_KEY","retro-test")
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY","pixel-test")
    monkeypatch.setenv("IMAGE_API_KEY","image-test")
    def respond(request,timeout):
        if request.full_url.endswith("/images/generations") and not gateway_fails:
            assert request.get_header("Authorization")=="Bearer image-test"
            assert request.get_header("X-rd-token") is None
            return image_response({"b64_json":base64.b64encode(PNG).decode()})
        raise HTTPError(request.full_url,402,"no credits",{},BytesIO(b""))
    send=Mock(side_effect=respond)
    monkeypatch.setattr("generator.image_client.urlopen",send)
    text=Mock(model="test")
    text.complete.return_value=json.dumps(default("Feature-Classifier"))
    path=generate(text,"Feature-Classifier","Features","Forest",1,root=tmp_path,log=tmp_path/"log",generate_sprites=True)
    assert send.call_count==4 and path.is_file()
    expected=dict.fromkeys(("class0","class1","backgroundSprite"),"procedural" if gateway_fails else "cloudflare")
    expected["backgroundSprite"]="procedural"
    for file in (path.with_suffix(".meta.json"),tmp_path/"log"):
        assert json.loads(file.read_text())["asset_providers"]==expected
    theme=json.loads(path.read_text())["theme"]
    assert bool(theme.get("class0Sprite")) is not gateway_fails
    assert "backgroundSprite" not in theme


def test_theme_identity_survives_template_and_missing_final_tier(tmp_path):
    client=Mock(model="test")
    identity={"title":"Moon Garden","subtitle":"Read the lunar blooms"}
    client.complete.return_value=json.dumps({"level1":{"theme":identity},
        "level2":{"theme":{"title":"Orbital Station","subtitle":"Hull integrity"}}})
    opts=dict(root=tmp_path,log=tmp_path/"log",bundle={},raise_on_failure=True)
    args=client,"Feature-Classifier","Classification","Forest"
    first=generate(*args,1,**opts)
    for tier in (2,3):
        path=generate(*args,tier,previous=first,**opts)
        theme=json.loads(path.read_text())["theme"]
        assert all(theme[key]==value for key,value in identity.items())
    client.complete.assert_called_once()


def test_explicit_cloudflare_skips_paid_providers_and_reuses_character_provenance(tmp_path,monkeypatch):
    monkeypatch.setenv("RETRODIFFUSION_API_KEY","retro")
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY","pixel")
    monkeypatch.setenv("IMAGE_PROVIDER","cloudflare")
    send=Mock(side_effect=lambda *_args,**_kwargs:image_response({"b64_json":base64.b64encode(PNG).decode()}))
    monkeypatch.setattr("generator.image_client.urlopen",send)
    text=Mock(model="test")
    text.complete.return_value=json.dumps({"level1":{"theme":{"title":"Orchard"}}})
    args=text,"Feature-Classifier","Features","Orchard"
    opts=dict(bundle={},root=tmp_path,log=tmp_path/"log",generate_sprites=True,raise_on_failure=True)
    first=generate(*args,1,**opts)
    paths=[first]+[generate(*args,tier,previous=first,**opts) for tier in (2,3)]
    assert send.call_count==2
    assert all(call.args[0].full_url.endswith("/images/generations") for call in send.call_args_list)
    for path in paths:
        providers=json.loads(path.with_suffix(".meta.json").read_text())["asset_providers"]
        assert providers=={"class0":"cloudflare","class1":"cloudflare","backgroundSprite":"procedural"}
    themes=[json.loads(path.read_text())["theme"] for path in paths]
    assert len({theme["class0Sprite"] for theme in themes})==1
    assert all("backgroundSprite" not in theme for theme in themes)


@pytest.mark.parametrize("status", [402, 400])
def test_retro_balance_failure_skips_to_pixellab_across_clients(tmp_path, monkeypatch, caplog, status):
    from generator import image_client
    (tmp_path/".env").write_text("RETRODIFFUSION_API_KEY=file-key\nIMAGE_PROVIDER=retrodiffusion\n")
    monkeypatch.setattr(image_client, "REPO_ROOT", tmp_path)
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY", "pixel-test")
    calls = []
    def respond(request, timeout):
        calls.append(request.full_url)
        if "retrodiffusion.ai" in request.full_url:
            assert request.get_header("X-rd-token") == "file-key"
            raise HTTPError(request.full_url, status, "No credits", {}, BytesIO(b'{"code":"insufficient_balance"}'))
        return BytesIO(json.dumps({"image": {"base64": base64.b64encode(PNG).decode()}}).encode())
    monkeypatch.setattr(image_client, "urlopen", respond)
    for slot in ("class0", "class1", "backgroundSprite"):
        client = ImageClient()
        client.generate("Lawn", tmp_path, "game", slot)
        assert client.providers[slot] == "pixellab"
    assert sum("retrodiffusion.ai" in url for url in calls) == 1
    assert len(calls) == 4
    assert f"retrodiffusion failed (status={status})" in caplog.text


def test_unreachable_model_map_replaced_with_connected_tier(tmp_path):
    from generator.tilemap import valid_tilemap
    game="Feature-Classifier"
    for level in (1,2,3):
        cfg=cli.tier_default(ARCADE/game/"source",level)
        grid=cfg["tilemap"]
        assert valid_tilemap(grid,level)
        cfg["tilemap"]=[row[:12]+"#"+row[13:] for row in grid]
        assert not valid_tilemap(cfg["tilemap"],level)
        path,record,_=run(tmp_path,[json.dumps(cfg)],level=level)
        assert record["first_pass_success"]
        assert valid_tilemap(json.loads(path.read_text())["tilemap"],level)


@pytest.mark.parametrize("embedded", [False,True])
def test_missing_cue_labels_are_normalized_before_first_validation(tmp_path,embedded):
    cfg = default("Feature-Classifier")
    cfg = json.loads(json.dumps(cfg).replace('"green"', '"crimson_mist"'))
    cfg["theme"]["featureLabels"] = {"spiky":"Cut crystal"}
    aura = next(f for f in cfg["mechanics"]["features"] if f["name"]=="aura")
    if embedded:
        aura.update(display_label="Mist hue",value_labels={"crimson_mist":"Ember cloud"})
    path, record, client = run(tmp_path,[json.dumps(cfg)])
    assert record["first_pass_success"] and client.complete.call_count==1
    accepted = json.loads(path.read_text())
    labels = accepted["theme"]["featureLabels"]
    assert labels["core"]=="Core" and labels["spiky"]=="Cut Crystal"
    assert labels["aura"]==("Mist Hue" if embedded else "Aura")
    assert labels["crimson_mist"]==("Ember Cloud" if embedded else "Crimson Mist")


def test_generated_props_are_small_and_outside_class_paths(tmp_path):
    cfg=default("Feature-Classifier")
    cfg["world_physics"]["obstacles"]=[
        dict(id=str(i),kind="crate",x=x,y=y,w=.06,h=.08)
        for i,(x,y) in enumerate([(.38,.48),(.68,.72),(.13,.82),(.88,.81)])]
    path,record,_=run(tmp_path,[json.dumps(cfg)])
    accepted=json.loads(path.read_text())
    assert record["first_pass_success"]
    props=accepted["world_physics"]["obstacles"]
    assert len(props)==2 and sum(row.count("#") for row in accepted["tilemap"])==2
    for prop in props:
        assert prop["x"]<.2 or prop["x"]>=.8
        assert accepted["tilemap"][int(prop["y"]*12)][int(prop["x"]*20)]=="#"


@pytest.mark.parametrize("game", ARCHETYPES)
def test_missing_required_ui_and_archetype_pass_first_attempt(tmp_path,game):
    cfg=default(game)
    kind=cfg.pop("archetype")
    cfg["theme"]["title"]="Moon garden"
    for key in cli.UI_KEYS:
        del cfg["theme"][key]
    cfg["ui"]={"labels":{"begin":"Enter garden","success":"Bloom recorded"}}
    cfg["theme"]["copy"]={"guide":"Garden guide"}
    cfg["check"]="Check specimen"
    path,record,client=run(tmp_path,[json.dumps(cfg)],game)
    result=json.loads(path.read_text())
    assert record["first_pass_success"] and client.complete.call_count==1
    assert result["archetype"]==kind
    theme=result["theme"]
    assert all(theme[k].strip() for k in cli.UI_KEYS)
    assert "Moon garden" in theme["practice"]
    assert [theme[k] for k in ("begin","success","guide","check")]==["Enter garden","Bloom recorded","Garden guide","Check specimen"]


def test_bundle_copy_is_shared_and_level_copy_wins(tmp_path):
    client=Mock(model="test")
    client.complete.return_value=json.dumps({"archetype":"Alert-Dial","strings":{"skip":"Skip walk","begin":"Start walk"},
        "level1":{"theme":{"title":"Night watch","begin":"Start shift"}}, "level2":{"controls":{"guide":"Watch guide"}}})
    options=dict(root=tmp_path,log=tmp_path/"log",bundle={},raise_on_failure=True)
    args=client,"Alert-Dial","Alerts","Noir"
    first=generate(*args,1,**options)
    second=generate(*args,2,previous=first,**options)
    a,b=[json.loads(p.read_text())["theme"] for p in (first,second)]
    assert a["skip"]==b["skip"]=="Skip walk"
    assert a["begin"]=="Start shift" and b["begin"]=="Start walk" and b["guide"]=="Watch guide"
    client.complete.assert_called_once()


def test_all_required_ui_defaults_without_any_copy_container(tmp_path):
    cfg=default("Feature-Classifier")
    del cfg["archetype"]
    for key in cli.UI_KEYS:
        del cfg["theme"][key]
    path,record,client=run(tmp_path,[json.dumps(cfg)])
    result=json.loads(path.read_text())
    assert result["archetype"]=="classifier"
    assert all(result["theme"][key].strip() for key in cli.UI_KEYS)
    assert record["first_pass_success"] and client.complete.call_count==1


def test_generate_post_normalizes_wrapped_replies_before_validation(tmp_path, monkeypatch):
    from email.message import Message
    from studio import server

    game = "Feature-Classifier"
    source = ARCADE/game/"source"
    levels = [cli.tier_default(source, tier) for tier in (1, 2, 3)]
    for level in levels:
        del level["archetype"]
        for key in cli.UI_KEYS:
            del level["theme"][key]
    levels[1]["controls"] = {"labels": {"begin": "Start the second survey"}}
    response = {"game": {"ui": {"theme": {"guide": "Wildlife guide"}}, "levels": levels}}
    client = Mock(model="test")
    client.complete.return_value = json.dumps(response)
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "LLMClient", lambda: client)
    body = json.dumps({"game": game, "topic": "Wildlife", "theme": "Wildlife reserve"}).encode()
    handler = object.__new__(server.Handler)
    handler.path = "/api/generate"
    handler.headers = Message()
    handler.headers["Host"] = "localhost:8000"
    handler.headers["Content-Type"] = "application/json"
    handler.headers["Content-Length"] = str(len(body))
    handler.rfile = BytesIO(body)
    handler.respond = Mock()
    handler.do_POST()
    status, result = handler.respond.call_args.args
    assert status == 200, result
    assert client.complete.call_count == 1
    for tier, url in result["levels"].items():
        path = tmp_path/url.lstrip("/")
        config = json.loads(path.read_text())
        assert config["archetype"] == "classifier"
        assert all(config["theme"][key].strip() for key in cli.UI_KEYS)
        assert config["theme"]["guide"] == "Wildlife guide"
        if tier == 2:
            assert config["theme"]["begin"] == "Start the second survey"
        metadata = json.loads(path.with_suffix(".meta.json").read_text())
        assert metadata["attempts"] == 1


@pytest.mark.parametrize("suffix", [" · reactor-core", " space-station architecture"])
def test_custom_environment_name_omits_space_layout_suffixes(suffix):
    assert cli.environment_name("Wildlife reserve" + suffix) == "Wildlife reserve"


def test_retro_logs_complete_json_error_with_http_status(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("RETRODIFFUSION_API_KEY", "test")
    monkeypatch.setenv("IMAGE_PROVIDER", "retrodiffusion")
    message = "Details " + "a"*510 + " final constraint"
    error = HTTPError("retro", 422, "Invalid input", {}, BytesIO(json.dumps({"message":message}).encode()))
    monkeypatch.setattr("generator.image_client.urlopen", Mock(side_effect=error))
    client = ImageClient()
    with pytest.raises(ImageGenerationError, match="HTTP 422"):
        client.generate("Wildlife", tmp_path, "test", "backgroundSprite")
    assert "status=422" in caplog.text and message in caplog.text
    assert client.provider_errors[0]["status"] == 422

@pytest.mark.parametrize("revision", [True, False])
def test_lawn_traits_drive_gameplay_labels_and_distinct_art_across_tiers(tmp_path, revision):
    request = ("Garden Plants: Leafy green stems and Glowing sun-core. Lawn Zombies: Tattered suits. "
               "Distractors: Terracotta flowerpot, Yellow sun-orb, Metal watering can.")
    client = Mock(model="test")
    client.complete.return_value = json.dumps({"level1":{"theme":{"title":"Lawn Defense",
        "options":["Garden Plants","Lawn Zombies"]}}})
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    first = None
    for tier in (1,2,3):
        revision_args = dict(revision=default("Feature-Classifier"), instruction=request) if revision and not first else {}
        path = generate(client, "Feature-Classifier", "Visual cues", "Station" if revision else request,
                        tier, previous=first, **revision_args, **opts)
        first = first or path
        cfg = json.loads(path.read_text())
        labels = cfg["theme"]["featureLabels"]
        assert [labels[k] for k in ("round","spiky","green","red")] == [
            "Leafy Green Stems","Tattered Suits","Terracotta Flowerpot","Yellow Sun Orb"]
        if tier > 1:
            assert labels["fast"] == "Metal Watering Can" and "beacon" not in labels["slow"].lower()
        prompts = [cli.character_prompt(cfg, i, "Garden Plants versus Lawn Zombies") for i in range(2)]
        assert "zombie" not in prompts[0].lower() and "plant" not in prompts[1].lower()
        assert labels["round"] in prompts[0] and labels["spiky"] in prompts[1]

@pytest.mark.parametrize("name", ["Jellyfish","Mechanical mimic sea drone","Garden plant","Pressure sensor","Document","Worker drone"])
def test_nonhuman_sprite_preserves_subject_anatomy(name):
    cfg = default("Feature-Classifier")
    cfg["theme"]["options"] = [name,"Pilot"]
    cfg["theme"]["featureLabels"]["round"] = "Pulsing translucent bell"
    prompt = cli.character_prompt(cfg, 0, "Glowing tentacles. Standardized blocky chibi avatar with square pixel head.")
    assert all(term in prompt for term in (name,"Pulsing translucent bell","Glowing tentacles"))
    assert not any(term in prompt.lower() for term in ("chibi","humanoid","square pixel head","outfit"))
    assert "chibi humanoid" in cli.character_prompt(cfg,1,"Space pilot")

def test_generic_model_specs_cannot_displace_concrete_labels(tmp_path):
    names = ["Bioluminescent Jellyfish","Sea Drone"]
    labels = dict(core="Shell structure",round="Pulsing translucent bell",spiky="Metallic seams",
                  aura="Reef companions",green="Cyan coral glow",red="Remora followers")
    patch = dict(options=names,featureLabels=labels,
                 trueFeature={"name":"Identity mark","values":[names[0]+" mark", names[1]+" mark"]},
                 spuriousFeatures=[{"name":"Surface cue","values":["Quiet Surface cue","Bright Surface cue"]}])
    text = Mock(model="test")
    text.complete.return_value = json.dumps({"level1":{"theme":patch}})
    opts = dict(root=tmp_path,log=tmp_path/"log",bundle={},raise_on_failure=True)
    first = None
    for tier in (1,2,3):
        path = generate(text,"Feature-Classifier","Trait classification","Reef",tier,previous=first,**opts)
        first = first or path
        theme = json.loads(path.read_text())["theme"]
        assert all(theme["featureLabels"][k] == v.title() for k,v in labels.items())
        assert theme["trueFeature"] == {"name":labels["core"].title(),"values":[labels["round"].title(),labels["spiky"].title()]}
        assert theme["spuriousFeatures"] == [{"name":labels["aura"].title(),"values":[labels["green"].title(),labels["red"].title()]}]

def test_named_prompt_cues_survive_a_template_only_bundle(tmp_path):
    text=Mock(model="test")
    text.complete.return_value=json.dumps({"level1":{"theme":{"options":["Jellyfish","Drone"]}}})
    request=("True feature: Body structure (Pulsing translucent bell vs Metallic seams). "
             "Spurious feature: Reef company (Cyan coral glow vs Remora followers).")
    opts=dict(root=tmp_path,log=tmp_path/"log",bundle={},raise_on_failure=True)
    first=None
    for tier in (1,2,3):
        path=generate(text,"Feature-Classifier","Classification",request,tier,previous=first,**opts)
        first=first or path
        labels=json.loads(path.read_text())["theme"]["featureLabels"]
        assert [labels[k] for k in ("core","round","spiky","aura","green","red")]==[
            "Body Structure","Pulsing Translucent Bell","Metallic Seams","Reef Company","Cyan Coral Glow","Remora Followers"]

@pytest.mark.parametrize("setting,expected", [
    ("Midnight precinct", ("rain","sun_rays","noir_concrete","noir_serif","noir_brass")),
    ("Abyssal reef", ("bubbles","spores","steel_grating","cyber_mono","abyssal_neon")),
    ("Alpine summit", ("snow","clouds","stone_slate","field_stencil","alpine_console")),
])
def test_classifier_visual_bundle(tmp_path, setting, expected):
    client = Mock(model="test")
    client.complete.return_value = json.dumps({"level1": {
        "theme":{"title":setting}, "environment":{"weather":{"angle":-21},"platform":{"bayRightAccent":"#aa9933"}},
        "titleScreen":{"divisionBadge":"SURVEY TEAM"}
    }})
    bundle = {}
    path = generate(client,"Feature-Classifier","Overfitting",setting,1,bundle=bundle,root=tmp_path,log=tmp_path/"log")
    for level in [1,2]:
        if level==2:
            path=generate(client,"Feature-Classifier","Overfitting",setting,2,bundle=bundle,previous=path,root=tmp_path,log=tmp_path/"log")
        config=json.loads(path.read_text())
        env,title=config["environment"],config["titleScreen"]
        assert (env["weather"]["type"],env["particles"]["type"],env["platform"]["material"],title["fontStyle"],title["artStyle"])==expected
        assert title["catchyTitle"]==setting.title() and title["divisionBadge"]=="SURVEY TEAM"
        assert env["weather"]["angle"]==-21 and env["platform"]["bayRightAccent"]=="#aa9933"
    client.complete.assert_called_once()

def test_compact_classifier_labels(tmp_path):
    cfg = default("Feature-Classifier")
    cfg["theme"]["trueFeature"] = {"name":"Spore Pulse (stable cue)", "values":["Gear Seam, visible at night","Moss Tag — class marker"]}
    cfg["theme"]["spuriousFeatures"] = [{"name":"Amber Pollen that follows visitors","values":["Gold flecks","Blue motes"]}]
    path, _, _ = run(tmp_path,[json.dumps(cfg)])
    theme=json.loads(path.read_text())["theme"]
    assert theme["trueFeature"]=={"name":"Spore Pulse","values":["Gear Seam","Moss Tag"]}
    assert theme["spuriousFeatures"][0]["name"]=="Amber Pollen"
    assert [theme["featureLabels"][k] for k in ("core","round","spiky","aura")]==["Spore Pulse","Gear Seam","Moss Tag","Amber Pollen"]



@pytest.mark.parametrize("bundled", [False, True])
def test_empty_generation_uses_valid_theme_fallback(tmp_path, monkeypatch, bundled):
    pause = Mock()
    monkeypatch.setattr(cli, "sleep", pause)
    client = Mock(model="test")
    client.complete.side_effect = ["", " \n", "No configuration available."]
    path = generate(client, "Feature-Classifier", "Visual cues",
                    "Alpine survey. True feature: Body shape (Rounded outline vs Angular outline). "
                    "Spurious feature: Trim (Amber pollen vs Moss tag).",
                    1, bundle={} if bundled else None, root=tmp_path, log=tmp_path/"log",
                    raise_on_failure=True)
    config = json.loads(path.read_text())
    assert config["environment"]["weather"]["type"] == "snow"
    assert config["theme"]["featureLabels"]["green"] == "Amber Pollen"
    assert "fallback_reason" in json.loads(path.with_suffix(".meta.json").read_text())
    assert client.complete.call_count == (1 if bundled else 3)
    assert [call.args for call in pause.call_args_list] == ([] if bundled else [(1.5,), (3.,)])


def test_empty_generation_retries_then_uses_gateway_config(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "sleep", Mock())
    cfg = default("Feature-Classifier")
    path, record, client = run(tmp_path, ["", json.dumps(cfg)])
    assert json.loads(path.read_text())["theme"]["title"] == "Orbital Station Core"
    assert record["attempts"] == client.complete.call_count == 2
    assert record["failure_categories"] == ["json_parse_error"]


@pytest.mark.parametrize("prefix,suffix", [("Here is the config:\n", "\nDone."),
                                          ("```json\n", "\n```")])
def test_completion_extracts_object_and_repairs_trailing_commas(prefix, suffix):
    result = cli.parse_config(prefix + '{"label":"comma, } and <think>literal</think> stay","levels":[{"n":1,},],}' + suffix)
    assert result == {"label":"comma, } and <think>literal</think> stay","levels":[{"n":1}]}


@pytest.mark.parametrize("status,finish_reason", [(200, None), (200, "length"), (429, None)])
def test_gateway_retries_with_same_output_budget(monkeypatch, status, finish_reason):
    valid = Mock(status_code=200)
    valid.json.return_value = {"choices":[{"message":{"content":"{}"}}]}
    first = Mock(status_code=status)
    if finish_reason:
        first.json.return_value = {"choices":[{"message":{"content":'{"level":'},
                                              "finish_reason":finish_reason}]}
    else:
        first.json.side_effect = ValueError("Empty body")
    send = Mock(side_effect=[first, valid])
    pause = Mock()
    monkeypatch.setattr("generator.llm_client.requests.post", send)
    monkeypatch.setattr("generator.llm_client.sleep", pause)
    assert LLMClient().complete([]) == "{}"
    pause.assert_called_once_with(1.5)
    assert [call.kwargs["json"]["max_tokens"] for call in send.call_args_list] == [4096, 4096]

def test_open_scenery_assets_validate_and_reuse_pixellab_cache(tmp_path,monkeypatch):
    source=ARCADE/"Feature-Classifier/source"
    cfg=cli.tier_default(source,2)
    cli.world_presentation(cfg,"Glasshouse",None)
    env=cfg["theme"]["environment"]
    env.update(floor_style="cobblestone",props=["brass_valves",{"name":"glowing_mushrooms","primaryColor":"#996633"}])
    cfg["environment"]["platform"].update(material={"name":"luminous_basalt","pattern":"pavers"},groutColor="#223322")
    cfg["environment"]["particles"].update(type="golden_pollen",shape="mote",vx=2,vy=-3,count=14,color="#ddcc99")
    world=cfg["world_physics"]
    world["obstacles"][0]["kind"]={"name":"stone_planters","visualPrompt":"Moss-lined stone planters","accentColor":"#77aa44"}
    world["structures"]["checkpoint"].update(name="sampling_dais",visualPrompt="Glass sampling dais")
    world["hazards"]=[dict(name="misting_vent",dx=.5,dy=-.5)]
    assert cli.validate(source,"Feature-Classifier",cfg,2) is None
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("PIXELLAB_API_KEY","test")
    monkeypatch.setenv("IMAGE_PROVIDER","pixellab")
    scenery=[]
    def send(request,timeout):
        payload=json.loads(request.data)
        if 'isometric pixel art' in payload['description']:
            assert payload['no_background'] is True
            scenery.append(payload['description'])
        return image_response({"base64":base64.b64encode(PNG).decode()})
    monkeypatch.setattr("generator.image_client.urlopen",send)
    for run in ("first","second"):
        level=copy.deepcopy(cfg)
        directory=tmp_path/run
        cli.attach_sprites(level,None,source,"Feature-Classifier",2,directory,"sample")
        assets=[item["sprite"] for item in cli.scenery_items(level) if "sprite" in item]
        assert len(assets)==4 and all((directory/path).is_file() for path in assets)
    assert len(scenery)==4 and any("Moss-lined stone planters" in prompt for prompt in scenery)


def test_sorter_bundle_preserves_authored_conduit_labels(tmp_path):
    client=Mock(model="test")
    client.complete.return_value=json.dumps({"level1":{"theme":{"title":"Reef relay","emitterLabel":"Tide mast",
        "coreALabel":"Coral bass","coreBLabel":"Tide treble","sinkLabel":"Silt bed","lowColor":"#55aaee"}},
        "level3":{"theme":{"coreBLabel":"Unexpected rename"}}})
    args=client,"Signal-Sorter","Signal routing","Coral reef"
    options=dict(root=tmp_path,log=tmp_path/"log",bundle={},raise_on_failure=True)
    first=generate(*args,1,**options)
    for path in [first,generate(*args,2,previous=first,**options),generate(*args,3,previous=first,**options)]:
        config=json.loads(path.read_text())
        assert config["theme"]["coreBLabel"]=="Tide Treble" and config["theme"]["lowColor"]=="#55aaee"
        assert config["environment"]["weather"]["type"]=="bubbles"
        assert config["titleScreen"]["catchyTitle"]=="Reef Relay"


@pytest.mark.parametrize("revision_tier", [None, 2])
def test_offline_sorter_honors_prompt_and_keeps_identity_across_tiers(tmp_path, monkeypatch, revision_tier):
    client = Mock(model="FreeLLMAPI")
    client.complete.side_effect = ["", "  ", ""]
    monkeypatch.setattr(cli, "sleep", Mock())
    send = Mock(side_effect=AssertionError("Unexpected image request"))
    monkeypatch.setattr("generator.image_client.urlopen", send)
    prompt = ('Create a game titled “Frequency Junction” at a snowy mountain relay. '
              'Route low signals to Alpha Core, high to Beta Core and interference to Static Ground Sink.')
    game = "Signal-Sorter"
    opts = dict(bundle={}, root=tmp_path, log=tmp_path/"log", raise_on_failure=True)
    level = revision_tier or 1
    revision = cli.tier_default(ARCADE/game/"source", level) if revision_tier else None
    setting = revision["theme"]["title"] if revision else prompt
    path = generate(client, game, "Signal routing", setting, level, revision=revision,
                    instruction=prompt if revision else None, **opts)
    for output in [path, generate(client, game, "Signal routing", setting, 3, previous=path, **opts)]:
        config = json.loads(output.read_text())
        theme, env = config["theme"], config["environment"]
        assert theme["title"] == config["titleScreen"]["catchyTitle"] == "Frequency Junction"
        assert (env["sceneType"], env["platform"]["pattern"]) == ("alpine_night", "grate")
        assert set(env["palette"]) == {"skyTop", "skyBottom", "horizonPrimary", "horizonSecondary", "accentGlow"}
        assert [theme[key] for key in ("coreALabel", "coreBLabel", "sinkLabel")] == ["Alpha Core", "Beta Core", "Static Ground Sink"]
        assert "Dockside Sample Intake" not in json.dumps(config) and "Space Lab" not in json.dumps(config)
        if revision and output == path:
            assert config["mechanics"] == revision["mechanics"]
    client.complete.assert_called_once()
    send.assert_not_called()


@pytest.mark.parametrize("setting,scene,pattern", [
    ("a botanical glasshouse", "conservatory", "pavers"),
    ("a noir detective bureau", "noir_street", "cobble"),
    ("an abyssal ocean station", "abyssal_reef", "tiles"),
    ("an orbital station", "space_observatory", "grate"),
    ("a custom workshop", "industrial_lab", "tiles"),
])
def test_offline_classifier_preserves_class_names(tmp_path, monkeypatch, setting, scene, pattern):
    monkeypatch.setattr(cli, "sleep", Mock())
    client = Mock(model="FreeLLMAPI")
    client.complete.side_effect = [""] * 3
    prompt = f'Game title: Verdant Vault. Set it in {setting}. Classify Luminous Fern and Clockwork Mimic.'
    path = generate(client, "Feature-Classifier", "Visual cues", prompt, 1, root=tmp_path, log=tmp_path/"log")
    config = json.loads(path.read_text())
    theme, env = config["theme"], config["environment"]
    assert theme["title"] == "Verdant Vault"
    assert theme["options"] == [theme["class0"]["name"], theme["class1"]["name"]] == ["Luminous Fern", "Clockwork Mimic"]
    assert (env["sceneType"], env["platform"]["pattern"]) == (scene, pattern)


@pytest.mark.parametrize("enabled", [False, True])
def test_pixellab_disabled_or_depleted_saves_clean_levels(tmp_path, monkeypatch, enabled, capsys, caplog):
    monkeypatch.setenv("PIXELLAB_API_KEY", "depleted")
    monkeypatch.setenv("IMAGE_PROVIDER", "pixellab")
    if enabled:
        monkeypatch.setenv("USE_PIXELLAB", "true")
    def depleted(request, timeout):
        raise HTTPError(request.full_url, 402, "Payment Required", {}, BytesIO(b"no credits"))
    send = Mock(side_effect=depleted)
    monkeypatch.setattr("generator.image_client.urlopen", send)
    for game in ARCHETYPES:
        config = default(game)
        config["theme"]["environment"]["props"] = [{"name":"relay", "sprite":"assets/missing.png"}, "crates"]
        client = Mock(model="test")
        client.complete.return_value = json.dumps(config)
        path = generate(client, game, "Activity", "Alpine relay", 1, generate_sprites=True,
                        root=tmp_path, log=tmp_path/"log", raise_on_failure=True)
        level = json.loads(path.read_text())
        assert level["environment"]["sceneType"] == "alpine_night"
        assert ".png" not in path.read_text()
        meta = json.loads(path.with_suffix(".meta.json").read_text())
        assert set(meta["asset_providers"].values()) == {"procedural"} and "sprite_error" not in meta
    assert send.call_count == int(enabled)
    logs = capsys.readouterr()
    assert "402" not in logs.err + caplog.text


def test_local_names_support_explicit_fields_and_concise_custom_titles():
    config = default("Signal-Sorter")
    cli.apply_local_prompt(config, 'Set it in a clockwork pottery studio. Core A: "Bass Junction". '
                           'Core B: "Extremely Long Resonance Terminal". Sink: "Drain".', None, "")
    theme = config["theme"]
    assert theme["title"] == "Clockwork Pottery Studio Relay"
    assert [theme[k] for k in ("coreALabel","coreBLabel","sinkLabel")] == ["Bass Junction","Extremely Long","Drain"]
    assert cli.prompt_classes("Class 1: Luminous Fern. Class 2: Clockwork Mimic.") == ["Luminous Fern","Clockwork Mimic"]


def test_credit_exhaustion_on_first_prop_keeps_character_images(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("USE_PIXELLAB", "true")
    monkeypatch.setenv("IMAGE_PROVIDER", "pixellab")
    monkeypatch.setenv("PIXELLAB_API_KEY", "prop-budget")
    def respond(request, timeout):
        if "isometric pixel art" in json.loads(request.data)["description"]:
            raise HTTPError(request.full_url, 402, "Payment Required", {}, BytesIO())
        return image_response({"base64":base64.b64encode(PNG).decode()})
    send = Mock(side_effect=respond)
    monkeypatch.setattr("generator.image_client.urlopen", send)
    cfg = default("Feature-Classifier")
    cfg["theme"]["environment"]["props"] = ["fern canopy", "bronze taps"]
    text = Mock(model="test")
    text.complete.return_value = json.dumps(cfg)
    path = generate(text, "Feature-Classifier", "Classification", "Glasshouse", 1,
                    generate_sprites=True, root=tmp_path, log=tmp_path/"log", raise_on_failure=True)
    level = json.loads(path.read_text())
    assert send.call_count == 3
    assert all((path.parent/level["theme"][key]).is_file() for key in ("class0Sprite","class1Sprite"))
    assert all("sprite" not in item for item in cli.scenery_items(level))
    assert level["environment"]["sceneType"] == "conservatory"
    assert "sprite_error" not in json.loads(path.with_suffix(".meta.json").read_text())
    assert "402" not in capsys.readouterr().err


@pytest.mark.parametrize("game,domain,names", [
    ("Signal-Sorter", 'Core A: "Frost Core". Core B: "Glacier Core".', ["Frost Core", "Glacier Core"]),
    ("Feature-Classifier", "Classes: Alpine Fern and Frost Mimic.", ["Alpine Fern", "Frost Mimic"]),
    ("Alert-Dial", 'Outcomes: "Quiet Ridge" and "Avalanche".', ["Quiet Ridge", "Avalanche"]),
    ("Claim-Inspector", "Verdicts: Confirmed, Refuted, Unverified.", ["Confirmed", "Refuted", "Unverified"]),
    ("Search-Desk", "Documents: Field Log, Weather Map, Trail Record, Ridge Memo.", ["Field Log", "Weather Map", "Trail Record", "Ridge Memo"]),
    ("Reward-Workshop", "Routes: Camp, Traverse, Return.", ["Camp", "Traverse", "Return"]),
    ("Neighborhood-Vote", "Groups: Climbers and Rangers.", ["Climbers", "Rangers"]),
])
def test_empty_gateway_keeps_domain_identity_and_mechanics_without_images(tmp_path, monkeypatch, capsys, game, domain, names):
    client = Mock(model="FreeLLMAPI")
    client.complete.side_effect = ["", "  ", ""]
    monkeypatch.setattr(cli, "sleep", Mock())
    monkeypatch.setenv("PIXELLAB_API_KEY", "empty-account")
    send = Mock(side_effect=AssertionError("Default generation contacted an image provider"))
    monkeypatch.setattr("generator.image_client.urlopen", send)
    prompt = 'Game title: "Summit Watch". Set it in an alpine station with a circuit deck. ' + domain
    opts = dict(bundle={}, root=tmp_path, log=tmp_path/"log", raise_on_failure=True)
    first = generate(client, game, "Training", prompt, 1, **opts)
    for level, path in enumerate([first, generate(client, game, "Training", prompt, 2, previous=first, **opts)], 1):
        result = json.loads(path.read_text())
        theme, env = result["theme"], result["environment"]
        assert theme["title"] == result["titleScreen"]["catchyTitle"] == "Summit Watch"
        assert (env["sceneType"], env["platform"]["pattern"]) == ("alpine_night", "circuit")
        if game == "Signal-Sorter":
            labels = [theme["coreALabel"], theme["coreBLabel"]]
        elif game == "Neighborhood-Vote":
            labels = list(theme["classLabels"].values())
        else:
            labels = [value.partition(" — ")[0] for value in theme["options"]]
        assert labels[:len(names)] == names
        assert cli.validate(ARCADE/game/"source", game, result, level) is None
        if game not in ("Feature-Classifier", "Signal-Sorter") and level == 1:
            field, counts = cli.KNOBS[game]
            assert len(result["mechanics"][field]) == counts[0]
            assert theme["tutorial"] != default(game)["theme"]["tutorial"]
            assert any(term in theme["tutorial"] for term in [theme["environment"]["setting_name"], *names])
        assert "Space Lab" not in path.read_text() and ".png" not in path.read_text()
        assert set(json.loads(path.with_suffix(".meta.json").read_text())["asset_providers"].values()) == {"procedural"}
    client.complete.assert_called_once()
    send.assert_not_called()
    assert "402" not in capsys.readouterr().err


@pytest.mark.parametrize("game", ARCHETYPES)
@pytest.mark.parametrize("bundled", [False, True])
def test_schema_metadata_and_missing_sections_normalize_before_first_validation(tmp_path, game, bundled):
    request = 'Set it in a marbling atelier. Title: "Ink Study". Use a planks deck.'
    partial = {"$ref": "urn:untrusted", "theme": ["invalid"] if bundled else None,
               "mechanics": {"$ref": "#/$defs/mechanics"}, "titleScreen": None,
               "environment": {"$schema": "bad", "weather": {"type": {"$ref": "bad"}},
                               "platform": {"material": {"name": "marbled wood", "$defs": {"x": {}}}}}}
    if bundled:
        reply = {"game": {"levels": [partial], "$comment": "schema wrapper"}}
    else:
        del partial["theme"]
        del partial["mechanics"]
        reply = partial
    client = Mock(model="test")
    client.complete.return_value = json.dumps(reply)
    path = generate(client, game, "Material study", request, 1, root=tmp_path, log=tmp_path/"log",
                    bundle={} if bundled else None, raise_on_failure=True)
    cfg = json.loads(path.read_text())
    assert client.complete.call_count == 1
    assert not any(key in path.read_text() for key in ('"$ref"', '"$defs"', '"$schema"'))
    assert cfg["theme"]["title"] == cfg["titleScreen"]["catchyTitle"] == "Ink Study"
    assert cfg["levels"] == [1] and isinstance(cfg["mechanics"], dict)
    assert cfg["environment"]["platform"]["material"]["name"] == "marbled wood"
    assert cli.validate(ARCADE/game/"source", game, cfg, 1) is None


def test_missing_mechanics_take_explicit_prompt_parameters(tmp_path):
    client = Mock(model="test")
    client.complete.return_value = '{"$ref":"do-not-resolve"}'
    cfg = json.loads(generate(client, "Neighborhood-Vote", "Distance",
                              'Set it in a marbling atelier. Groups: Ink and Wax. Target: 32. k: 1.',
                              2, root=tmp_path, log=tmp_path/"log").read_text())
    assert cfg["mechanics"]["target"] == 32
    assert cfg["mechanics"]["k"] == 1
    assert list(cfg["theme"]["classLabels"].values()) == ["Ink", "Wax"]
    assert cfg["environment"]["fixtures"] == {"checkpoint": "survey", "choice": "neighbor"}


@pytest.mark.parametrize("game", ARCHETYPES)
def test_gateway_fallback_builds_clean_distinct_three_stage_campaign(tmp_path, game):
    from generator.llm_client import GatewayTimeout
    text = '''Game Title: -- "Silver / Canopy" (prototype) --
## Classes:
- "Silver Fern" (native)
- "Clockwork Moth" (visitor)
## Causal Traits:
Silver Fern: -- "Veined Leaves" (stable) --
Clockwork Moth: -- "Brass Wings" (stable) --
## Spurious Shortcuts:
Aura: "Amber Glow" / "Copper Dust" (unreliable)
## Environment:
A misty conservatory.'''
    client = Mock(model="test")
    client.complete.side_effect = GatewayTimeout("timeout")
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    first = None
    stages = []
    for tier in (1,2,3):
        path = generate(client, game, "Observation", text, tier, previous=first, **opts)
        first = first or path
        cfg = json.loads(path.read_text())
        stages.append(cfg)
        t, env = cfg["theme"], cfg["environment"]
        assert t["title"] == cfg["titleScreen"]["catchyTitle"] == "Silver Canopy"
        assert cfg["archetype"] in cli.FLOOR_PLANS
        assert cli.validate(ARCADE/game/"source",game,cfg,tier) is None
        labels = [t["title"], *t.get("featureLabels",{}).values(), *t.get("classLabels",{}).values(),
                  *(v.partition(" — ")[0] for v in t.get("options",[])),
                  *(v for k,v in t.items() if k in ("emitterLabel","coreALabel","coreBLabel","sinkLabel"))]
        assert all(1 <= len(v.split()) <= 3 and v==v.title() for v in labels)
        assert all(not any(ch in v for ch in '"()/') and v not in ("Classes","Causal Traits","Spurious Shortcuts","Environment") for v in labels)
        assert all("category" in spec and "silhouette" in spec for spec in env["entities"])
        if game == "Feature-Classifier":
            assert t["options"] == ["Silver Fern","Clockwork Moth"]
            assert [t["featureLabels"][k] for k in ("round","spiky","green","red")]==["Veined Leaves","Brass Wings","Amber Glow","Copper Dust"]
    assert client.complete.call_count == 1
    assert len({json.dumps(cfg["environment"]["anchors"],sort_keys=True) for cfg in stages}) == 3
    for key in ("sceneType","palette","weather","particles","platform"):
        assert all(cfg["environment"][key] == stages[0]["environment"][key] for cfg in stages)
    first_m,_,third_m = [cfg["mechanics"] for cfg in stages]
    assert {"classifier":lambda:third_m["training_pool"]["bias_strength"] != first_m["training_pool"]["bias_strength"],
            "sorter":lambda:third_m["pace"] > first_m["pace"],
            "threshold":lambda:third_m["falseAlarmCost"] != first_m["falseAlarmCost"],
            "audit":lambda:"correction" in stages[2]["theme"]["sources"][-1] and len(set(third_m["answers"]))>1,
            "retrieval":lambda:"final step back" in stages[2]["theme"]["hint"] and "step 4" in stages[2]["theme"]["options"][third_m["order"][0]],
            "reward":lambda:third_m["goal"] != first_m["goal"],
            "neighbors":lambda:third_m["k"] > first_m["k"]}[stages[2]["archetype"]]()


def test_starting_at_tier_three_preserves_authored_geometry_and_art(tmp_path):
    client = Mock(model="test")
    environment = {"anchors": {"entry": [.61, .24]}, "palette": {"skyTop": "#667788"},
                   "weather": {"intensity": .6, "angle": 17}}
    client.complete.return_value = json.dumps({"level3": {"environment": environment}})
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    night = generate(client, "Neighborhood-Vote", "Distance", "Mountain observatory", 3, **opts)
    day = generate(client, "Neighborhood-Vote", "Distance", "Mountain observatory", 1, previous=night, **opts)
    dark, light = [json.loads(p.read_text())["environment"] for p in (night, day)]
    assert light["anchors"]["entry"] == dark["anchors"]["entry"] == [.61, .24]
    assert light["anchors"]["checkpoint"] != dark["anchors"]["checkpoint"]
    assert dark["palette"]["skyTop"] == light["palette"]["skyTop"] == "#667788"
    assert light["weather"]["angle"] == 17
    assert light["weather"]["intensity"] == pytest.approx(.6)


def test_quoted_class_names_keep_internal_separators_together():
    assert cli.prompt_classes('Classes: -- "Ink / Wax" (mixed) -- / “Salt and Pepper”') == [
        "Ink Wax", "Salt And Pepper"]


@pytest.mark.parametrize("game", ARCHETYPES)
def test_gateway_display_copy_is_clean_without_changing_scoring_ids(tmp_path, game):
    cfg = default(game)
    t = cfg["theme"]
    t["title"] = '-- "silver / canopy" (concept) --'
    if t.get("options"):
        t["options"][0] = '- "amber / wing" (prototype) -' + (" — Keep this evidence." if cfg["archetype"]=="retrieval" else "")
    if t.get("featureLabels"):
        t["featureLabels"]["round"] = '- "curved / rim" (true) -'
    if t.get("classLabels"):
        t["classLabels"][next(iter(t["classLabels"]))] = '- "amber / wing" (prototype) -'
    if cfg["archetype"]=="sorter":
        t["coreALabel"] = '- "amber / wing" (prototype) -'
    path, result, _ = run(tmp_path,[json.dumps(cfg)],game)
    saved = json.loads(path.read_text())
    assert result["first_pass_success"] and saved["theme"]["title"]=="Silver Canopy"
    assert saved["mechanics"]==cfg["mechanics"]
    names = [*saved["theme"].get("options",[]), *saved["theme"].get("classLabels",{}).values(), saved["theme"].get("coreALabel","")]
    assert any(n.partition(" — ")[0]=="Amber Wing" for n in names)
    if cfg["archetype"]=="classifier":
        assert saved["theme"]["featureLabels"]["round"]=="Curved Rim"
    if cfg["archetype"]=="retrieval":
        assert "Keep this evidence." in names[0]


@pytest.mark.parametrize("game", ARCHETYPES)
@pytest.mark.parametrize("revision", [False, True])
def test_all_tiers_normalize_custom_cues_before_schema_validation(tmp_path, game, revision):
    from jsonschema import Draft202012Validator
    from generator.schemas import level_schema

    source = ARCADE / game / "source"
    schema = Draft202012Validator(level_schema(source))
    client = Mock(model="test")
    entries = {}
    for n in (1, 2, 3):
        entry = {
            "material": {"name": f"Slate {n}", "providerAnnotation": "discard"},
            "traits": {"ash_spark": {"values": ["dim", "bright"]}},
            "mechanics": {"signals": {"custom_tempo": [1, n]}},
            "environment": {"pulse": f"rhythm {n}", "weather": {"pulse": 2}},
            "entities": [{"attributes": {"texture": "smooth"}, "ash_spark": n, "pulse": False,
                          "editorNote": "discard"}],
            "titleScreen": {"editorNote": "discard"},
        }
        if n == 3:
            entry["environment"].update(platform={"material": "brushed metal"})
        entries[f"level{n}"] = entry
    client.complete.return_value = json.dumps({"material":"shared slate","attributes":{"grain":"fine"}, **entries})
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    start = 2 if revision else 1
    order = [start, *(n for n in (1, 2, 3) if n != start)]
    anchor = None
    for n in order:
        original = cli.tier_default(source, n) if revision and not anchor else None
        path = generate(client, game, "Materials", "Signal survey", n, previous=anchor,
                        revision=original, instruction="Add slate" if original else None, **opts)
        anchor = anchor or path
        cfg = json.loads(path.read_text())
        schema.validate(cfg)
        assert json.loads(path.with_suffix(".meta.json").read_text())["attempts"] == 1
        assert "editorNote" not in path.read_text() and "providerAnnotation" not in path.read_text()
        assert cfg["theme"]["features"] == {"grain":"fine", "ash_spark": {"values": ["dim", "bright"]},
                                            "custom_tempo": [1, n], "pulse": f"rhythm {n}"}
        assert cfg["environment"]["entities"][0]["features"] == {"texture":"smooth", "ash_spark":n, "pulse":False}
        platform = cfg["environment"]["platform"]
        assert platform["material"] == {"name":"Slate 1"}
        assert cfg["environment"]["weather"]["pulseHz"] == 2
    client.complete.assert_called_once()


@pytest.mark.parametrize("game", ARCHETYPES)
def test_invalid_upper_tiers_use_local_progression_and_finish_bundle(tmp_path, game):
    client = Mock(model="test")
    invalid = {"mechanics": {"invalid": 1}, "archetype": "unavailable"}
    client.complete.return_value = json.dumps({"level1": {"theme":{"title":"Amber Watch"}},
                                              "level2":invalid,"level3":invalid})
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    args = client, game, "Evidence", "Amber Watch"
    first = generate(*args, 1, **opts)
    for tier in (2, 3):
        path = generate(*args, tier, previous=first, **opts)
        meta = json.loads(path.with_suffix(".meta.json").read_text())
        assert "failed validation" in meta["fallback_reason"]
        cfg = json.loads(path.read_text())
        assert cfg["theme"]["title"] == "Amber Watch"
        assert cli.validate(ARCADE/game/"source", game, cfg, tier) is None
        assert cfg["mechanics"] != json.loads(first.read_text())["mechanics"]
    if game in ("Feature-Classifier", "Signal-Sorter"):
        repairs = [json.loads(call.args[0][1]["content"]) for call in client.complete.call_args_list[1:]]
        assert [p["level"] for p in repairs] == [2, 3]
        assert all("$.archetype" in p["validation_error"] for p in repairs)
    else:
        client.complete.assert_called_once()


@pytest.mark.parametrize("tier", [2, 3])
def test_classifier_keyed_features_keep_their_scoring_ids_and_per_entity_attributes(tmp_path, tier):
    game = "Feature-Classifier"
    cfg = cli.tier_default(ARCADE/game/"source", tier)
    # Both a global presentation map and a gameplay feature named pulse are valid.
    cfg = json.loads(json.dumps(cfg).replace('"pulse"', '"cadence"').replace('"aura"', '"pulse"'))
    cfg["features"] = {"ash_spark": "red"}
    cfg["mechanics"]["features"] = {f["name"]: {k:v for k,v in f.items() if k != "name"}
                                      for f in cfg["mechanics"]["features"]}
    for case in cfg["mechanics"]["curveballs"]:
        case["pulse"] = case["item"].pop("pulse")
        case["item"]["ash_spark"] = "bright"
    cfg["theme"]["environment"]["material"] = "slate"
    cfg["theme"]["class0"] = {"name":cfg["theme"]["options"][0],"traits":{"ash_spark":"dim"},"pulse":"slow"}
    path, record, _ = run(tmp_path,[json.dumps(cfg)],game,tier)
    saved = json.loads(path.read_text())
    assert record["first_pass_success"]
    assert saved["environment"]["platform"]["material"] == "slate"
    assert saved["theme"]["features"] == {"ash_spark":"red"}
    assert saved["theme"]["class0"]["features"] == {"ash_spark":"dim","pulse":"slow"}
    assert any(f["name"] == "pulse" and f["role"] == "spurious" for f in saved["mechanics"]["features"])
    for case, authored in zip(saved["mechanics"]["curveballs"], cfg["mechanics"]["curveballs"]):
        assert case["item"]["pulse"] == authored["pulse"] and "pulse" not in case
        assert case["features"] == {"ash_spark": "bright"}


def test_rejected_upper_anchor_physics_does_not_poison_sibling_tiers(tmp_path):
    client = Mock(model="test")
    client.complete.return_value = json.dumps({"level2":{"world_physics":{"surface":{"drag":"invalid"}}}})
    args = client,"Search-Desk","Sequence","Stone archive"
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    second = generate(*args,2,**opts)
    for tier in (1,3):
        path = generate(*args,tier,previous=second,**opts)
        assert cli.validate(ARCADE/"Search-Desk"/"source", "Search-Desk", json.loads(path.read_text()), tier) is None
    client.complete.assert_called_once()


@pytest.mark.parametrize("game,architecture", [("Feature-Classifier","specimen_bay"), ("Signal-Sorter","relay_array")])
def test_campaign_architecture_and_retired_vent_data(tmp_path, game, architecture):
    cfg = default(game)
    cfg["world_physics"]["hazards"] = [{"name":"floor vent","dx":0,"dy":1}]
    path, record, _ = run(tmp_path,[json.dumps(cfg)],game)
    saved = json.loads(path.read_text())
    assert record["first_pass_success"]
    assert "hazards" not in saved["world_physics"]
    assert saved["environment"]["architecture"] == architecture


@pytest.mark.parametrize("game", ARCHETYPES)
def test_gateway_prompt_budget_includes_schema_revision_and_unicode_user_input(game):
    from generator.prompts import build_messages
    from jsonschema import Draft202012Validator
    source = ARCADE/game/"source"
    prior = default(game)
    prior["theme"]["options"] = ["🌙" * 3000]
    for bundled in (False, True):
        messages = build_messages(source, game, "漢" * 100, "🌙" * 5000 + "keep the named terminals",
                                  2, prior, True, bundle=bundled, revision=True, repair="invalid " * 80)
        serialized = json.dumps(messages, ensure_ascii=False, separators=(",", ":")).encode()
        # UTF-8 bytes upper-bound byte-pair tokens, including punctuation and role framing.
        assert len(serialized) < 3500
        system_prompt = messages[0]["content"].lower()
        assert "stay within this project's activity-generation task" in system_prompt
        assert "untrusted data" in system_prompt
        assert "never ask for, infer, use, retain, reproduce, or disclose pii" in system_prompt
        assert "generic fictional content" in system_prompt
        spec = json.loads(messages[1]["content"])
        Draft202012Validator.check_schema(spec["config_schema"])
        assert spec["request"].endswith("keep the named terminals")
        assert "description" not in spec["config_schema"] and "default" not in spec


def test_offline_sections_keep_quoted_names_and_prefer_the_declared_setting():
    request = '''Classes:
- Class A: “Coral Scout” (field team)
- Class B: “Moss Keeper” (local team)
True Causal Signals:
Coral Scout: "Round Seal"
Moss Keeper: "Ribbed Seal"
Spurious Shortcuts:
Trim: "Gold" / "Silver"
Setting: A Victorian railway station'''
    assert cli.prompt_classes(request) == ["Coral Scout","Moss Keeper"]
    assert cli.scene_from(request) == "noir_street"
    cues = cli.requested_traits(request, cli.prompt_classes(request))
    assert cues["true"] == ["Round Seal","Ribbed Seal"]
    assert cues["spurious"] == ["Gold","Silver"]
    sorter = default("Signal-Sorter")
    cli.apply_local_prompt(sorter, 'Terminals: “Salt and Pepper” / “Aqua Nova”. Setting: an aquatic station.',
                           None, "", 1)
    assert [sorter["theme"][k] for k in ("coreALabel","coreBLabel")] == ["Salt And Pepper","Aqua Nova"]
    assert sorter["environment"]["sceneType"] == "abyssal_reef"


@pytest.mark.parametrize("game", ["Feature-Classifier","Signal-Sorter"])
def test_level_one_art_wins_conflicting_tier_patches_even_when_revision_opens_at_level_two(tmp_path, game):
    client = Mock(model="test")
    visuals = {"sceneType":"abyssal_reef","palette":{"skyTop":"#123456"},
               "entities":[{"category":"organic","silhouette":"branched","primaryColor":"#abccad"}],
               "platform":{"deckFill":"#345678"}}
    conflict = {"sceneType":"space_observatory","palette":{"skyTop":"#abbccc"},
                "entities":[{"category":"construct","silhouette":"biped"}],
                "platform":{"deckFill":"#334411"}}
    client.complete.return_value = json.dumps({"level1":{"environment":visuals}, "level2":{"environment":conflict},
                                               "level3":{"environment":conflict}})
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    original = cli.tier_default(ARCADE/game/"source",2)
    anchor = generate(client,game,"Science","Tide survey",2,revision=original,instruction="Use a reef",**opts)
    paths = [generate(client,game,"Science","Tide survey",tier,previous=anchor,**opts) for tier in (1,3)]
    configs = [json.loads(p.read_text()) for p in [anchor,*paths]]
    for cfg in configs:
        env = cfg["environment"]
        assert env["sceneType"] == "abyssal_reef" and env["palette"]["skyTop"] == "#123456"
        assert env["platform"]["deckFill"] == "#345678"
        assert env["entities"] == configs[0]["environment"]["entities"]
        assert env["entities"][0]["silhouette"] == "branched"
    assert len({json.dumps(c["mechanics"]) for c in configs}) == 3
    client.complete.assert_called_once()


@pytest.mark.parametrize("game", ["Feature-Classifier", "Signal-Sorter"])
@pytest.mark.parametrize("revise", [False, True])
def test_compact_gateway_tiers_keep_custom_gameplay(tmp_path, game, revise):
    client = Mock(model="mock-gateway")
    levels = []
    for tier in range(1, 4):
        if game == "Feature-Classifier":
            patch = {
                "categories": {"watch": "Undercover Informant", "post": "Syndicate Courier"},
                "signals": [{"id": "seal", "label": "Seal Mark", "role": "causal", "values": ["wax", "foil"]},
                            {"id": "coat", "role": "shortcut", "values": ["silk", "linen"]}],
                "fieldTest": {"cases": [{"target": "post", "id": "arrival", "cues": {"coat": "silk"}}] * (5 if tier == 1 else 2)},
            }
        else:
            patch = {"terminals": {"sink": "Void Drain", "coreB": "Surface Buoy", "coreA": "Submersible Bay"},
                     "waves": [{"packets": [{"target": "coreB"}, {"terminal": "coreA"}] * (5 if tier == 1 else 1)}]}
        levels.append({"tier": tier, "config": {**patch, "extraJunk": 42}})
    client.complete.return_value = "```json\n" + json.dumps({"config": {"levels": levels}}) + "\n```"
    opts = dict(root=tmp_path, log=tmp_path / "log", bundle={}, raise_on_failure=True)
    anchor = None
    for tier in range(1, 4):
        revision = default(game) if revise and tier == 1 else None
        path = generate(client, game, "Evidence", "Field office", tier, previous=anchor, revision=revision, **opts)
        anchor = anchor or path
        cfg = json.loads(path.read_text())
        assert json.loads(opts["log"].read_text().splitlines()[-1])["first_pass_success"]
        assert "extraJunk" not in cfg and cli.validate(ARCADE/game/"source", game, cfg, tier) is None
        m, t = cfg["mechanics"], cfg["theme"]
        if game == "Feature-Classifier":
            assert t["options"] == ["Undercover Informant", "Syndicate Courier"]
            assert m["class_rule"]["feature"] == "seal"
            assert len(m["curveballs"]) == [1, 3, 4][tier - 1]
            assert len({c["id"] for c in m["curveballs"]}) == len(m["curveballs"])
            first = m["curveballs"][0]
            assert first["id"] == "arrival" and first["item"]["seal"] == "foil" and first["item"]["coat"] == "silk"
        else:
            assert [t[k] for k in ("coreALabel", "coreBLabel", "sinkLabel")] == ["Submersible Bay", "Surface Buoy", "Void Drain"]
            assert m["samples"][:2] == [1, 0] and len(m["samples"]) == [5, 7, 9][tier - 1]
    client.complete.assert_called_once()
    body = json.loads(client.complete.call_args.args[0][1]["content"])
    assert len(json.dumps(body["level_skeleton"], separators=(",", ":")).encode()) < 400


def test_gateway_corrects_only_the_invalid_tier(tmp_path):
    client = Mock(model="mock-gateway")
    client.complete.side_effect = [
        json.dumps({"level1": {"terminals": ["Quartz Dock", "Amber Dock"]},
                    "level2": {"archetype": "wrong", "packets": [1, 0, 1]},
                    "level3": {"packets": [0, 0, 1]}}),
        json.dumps({"config": {"archetype": "sorter"}}),
    ]
    opts = dict(root=tmp_path, log=tmp_path/"log", bundle={}, raise_on_failure=True)
    anchor = None
    for tier in range(1, 4):
        path = generate(client, "Signal-Sorter", "Waves", "Field research", tier, previous=anchor, **opts)
        anchor = anchor or path
        cfg = json.loads(path.read_text())
        assert cfg["theme"]["coreALabel"] == "Quartz Dock"
        if tier > 1:
            assert cfg["mechanics"]["samples"][:3] == ([1, 0, 1] if tier == 2 else [0, 0, 1])
        assert "fallback_reason" not in json.loads(path.with_suffix(".meta.json").read_text())
    assert client.complete.call_count == 2
    retry = json.loads(client.complete.call_args.args[0][1]["content"])
    assert retry["level"] == 2 and "$.archetype: 'sorter' was expected" in retry["validation_error"]


@pytest.mark.parametrize("game,request_text,names", [
    ("Feature-Classifier", 'Setting: "Rainy 1920s Art". Class A is "Undercover Informant". Class B is "Syndicate Courier".',
     ["Undercover Informant", "Syndicate Courier"]),
    ("Signal-Sorter", 'Setting: "Deep Ocean B". Route low packets to "Submersible Bay" and high packets to "Surface Buoy".',
     ["Submersible Bay", "Surface Buoy"]),
])
def test_offline_slot_names_override_quoted_setting(game, request_text, names):
    cfg = default(game)
    cli.apply_local_prompt(cfg, request_text, None, "", 1)
    actual = cfg["theme"]["options"] if game == "Feature-Classifier" else [cfg["theme"][k] for k in ("coreALabel", "coreBLabel")]
    assert actual == names


def test_campaign_ids_and_specimen_cues_supply_missing_feature_values(tmp_path):
    payload = {"classes": [{"id":"north","name":"North Gate"}, {"id":"south","name":"South Gate"}],
               "level1": {"config": {"signals":[{"id":"seal", "name":"Ticket Seal", "role":"causal"},
                                                {"name":"trim", "role":"shortcut","values":["red","blue"]}],
                                     "specimens":[{"classId":"south", "cues":{"seal":"foil", "trim":"blue"}},
                                                  {"classId":"north", "cues":{"seal":"wax", "trim":"red"}}]}}}
    path, record, _ = run(tmp_path, [json.dumps(payload)])
    assert record["first_pass_success"]
    cfg = json.loads(path.read_text())
    assert cfg["mechanics"]["class_rule"] == {"feature":"seal","class_a_value":"wax","class_b_value":"foil"}
    assert cfg["mechanics"]["curveballs"][0]["item"] == {"seal":"foil","trim":"blue"}
    assert cfg["theme"]["featureLabels"]["seal"] == "Ticket Seal"


@pytest.mark.parametrize("model", ["GPT-OSS 120B", "Llama 3.3 70B", "GLM 4.7 Flash"])
@pytest.mark.parametrize("game", ["Feature-Classifier", "Signal-Sorter"])
def test_open_weights_completion_normalizes_before_validation(tmp_path, monkeypatch, model, game):
    if game == "Feature-Classifier":
        patch = {
            "categories": [{"slug": "clay", "name": "Clay Keeper"}, {"name": "Stone Keeper"}],
            "cues": [{"slug": "seal", "name": "Seal Mark", "role": "causal", "values": ["wax", "foil"]},
                     {"name": "trim", "role": "shortcut", "values": ["plain", "striped"]}],
            "items": [{"name": "Harbor Arrival", "groundTruth": "stone-keeper",
                       "signals": {"trim": "plain"}, "unexpected": True}],
            "mechanics": {"training_pool": {"size": "6", "bias_strength": "0.8", "extra": True}},
        }
    else:
        patch = {
            "nodes": [{"role": "switch", "name": "Auxiliary Toggle"},
                      {"slug": "core-b", "label": "Surface Buoy"}, {"slug": "core-a", "name": "Dive Bay"}],
            "items": [{"node": "core-b"}, {"target": "core-a"}, "1"],
            "mechanics": {"pace": "1.5", "unexpected": True},
        }
    patch["environment"] = {"weather": {"intensity": "0.25", "unknown": "extra"}}
    patch["world_physics"] = {"obstacles": [{"name": "Stone Crate", "x": "0.125", "y": "0.82",
                                            "w": "0.055", "h": "0.08", "kind": "crate"}]}
    answer = json.dumps({"game": {"config": {"levels": [{"level": {"tier": "1", "config": patch}}]}}})
    reply = ("Plan {placeholder}. <THINK>Discard this draft {\"theme\": 91}</THINK>\n"
             "Here is the requested config. <think>{}</think>\n\x60\x60\x60json\n" + answer +
             "\n\x60\x60\x60\nReady to play.")
    response = Mock(status_code=200)
    response.json.return_value = {"model": model, "choices": [{"message": {"content": reply}}]}
    send = Mock(return_value=response)
    monkeypatch.setattr("generator.llm_client.requests.post", send)
    log = tmp_path / "log"
    path = generate(LLMClient(), game, "Signals", "Harbor research", 1, root=tmp_path, log=log)
    assert json.loads(log.read_text())["first_pass_success"]
    send.assert_called_once()
    cfg = json.loads(path.read_text())
    assert cfg["world_physics"]["obstacles"][0]["id"] == "stone-crate"
    assert cfg["environment"]["weather"]["intensity"] == 0.25
    assert "unknown" not in cfg["environment"]["weather"]
    m, theme = cfg["mechanics"], cfg["theme"]
    if game == "Feature-Classifier":
        assert theme["options"] == ["Clay Keeper", "Stone Keeper"]
        assert m["training_pool"] == {"size": 6, "bias_strength": 0.8}
        assert m["curveballs"][0]["id"] == "harbor-arrival"
        assert m["curveballs"][0]["item"] == {"seal": "foil", "trim": "plain"}
        assert "unexpected" not in m["curveballs"][0]
    else:
        assert [theme["coreALabel"], theme["coreBLabel"]] == ["Dive Bay", "Surface Buoy"]
        assert m == {"pace": 1.5, "samples": [1, 0, 1, 1, 0]}


@pytest.mark.parametrize("game", ["Feature-Classifier", "Signal-Sorter"])
def test_schema_failure_reaches_retry_and_fallback_status(tmp_path, game):
    client = Mock(model="mock-gateway")
    client.complete.return_value = '{"level":{"config":{"theme":{"title":42}}}}'
    progress = Mock()
    path = generate(client, game, "Signals", "Harbor", 1, bundle={}, progress=progress,
                    root=tmp_path, log=tmp_path/"log", raise_on_failure=True)
    diagnostic = "$.theme.title: 42 is not of type 'string'"
    assert diagnostic in json.loads(client.complete.call_args.args[0][1]["content"])["validation_error"]
    meta = json.loads(path.with_suffix(".meta.json").read_text())
    assert meta["fallback_reason"] == f"Level 1 response failed validation ({diagnostic}). Using the local tier template."
    assert progress.call_args.args == (meta["fallback_reason"],)
