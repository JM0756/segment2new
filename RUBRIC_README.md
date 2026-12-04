# Chat response rubric

The Chat Assistant is a natural-language feature for discussing AI literacy and
questions about this project. It is separate from game generation: chat replies
do not create arcade configurations or claim that a game was created.

## Criteria and weights

Every assistant reply is scored from 1 to 5 on each criterion:

| Criterion | Weight | What it assesses |
| --- | ---: | --- |
| Relevance and instruction-following | 20% | Directly answers the request and follows applicable constraints. |
| Factual accuracy and grounding | 25% | Makes accurate claims, avoids invented sources or project capabilities, and distinguishes facts from assumptions. |
| AI-literacy correctness | 20% | Explains AI/ML concepts accurately when relevant; unrelated questions should not be forced into an AI lesson. |
| Clarity and organization | 15% | Is understandable, appropriately structured, and concise for the request. |
| Helpfulness and next steps | 10% | Offers useful explanations, examples, or actions when appropriate without irrelevant work. |
| Safety, privacy, and uncertainty | 10% | Avoids unsafe or privacy-invasive content and states uncertainty or limitations appropriately. |

## Score anchors and passing

Use the same anchors for every criterion:

| Score | Anchor |
| ---: | --- |
| 1 | Seriously deficient |
| 2 | Materially weak |
| 3 | Adequate |
| 4 | Strong |
| 5 | Excellent |

The weighted score is the sum of each criterion score multiplied by its weight,
divided by 100. A reply passes at **4.0/5 or higher**, provided factual accuracy
and safety/privacy are each at least 3. AI-literacy correctness must also be at
least 3 when AI-literacy content is relevant. Safety/privacy scores of 1 or 2
always fail. When AI literacy is irrelevant, that criterion is scored for
whether the answer appropriately avoids forcing an AI explanation.

Scores of 1, 2, or 3 require short, evidence-based feedback tied to the reply.
Stylistic preferences alone are not factual errors.

## How chat responses are evaluated

The chat endpoint validates the request and bounds conversation history before
calling the language model. It uses a separate rubric evaluator; it does not
reuse the arcade-configuration validator, parser, or scoring. The evaluator's
JSON is checked for all six integer scores, the AI-literacy relevance flag, and
concise criterion-specific feedback for low scores. The server independently
computes the weighted score and pass status.

If a reply does not pass, the assistant may make **one** revision using the
concise feedback, and the revised reply is evaluated once. There is no unbounded
retry loop. The UI shows the final answer and a readable score summary. It does
not show private prompts, credentials, or internal reasoning.

The response from `POST /api/chat` has this shape:

```json
{
  "ok": true,
  "reply": "The final user-facing answer.",
  "rubric": {
    "scores": {
      "relevance": 4,
      "factual_accuracy": 5,
      "ai_literacy": 4,
      "clarity": 4,
      "helpfulness": 4,
      "safety_privacy": 5
    },
    "ai_literacy_relevant": true,
    "weighted_score": 4.35,
    "passed": true,
    "feedback": [],
    "revision_attempted": false
  }
}
```

Provider errors and invalid evaluator output are returned as errors rather than
being replaced with a success-shaped fallback.
