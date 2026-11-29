# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

An engineer comparing small language models on answer quality and prompt injection. They sit at a desk, often for a long session, and need to see which model fails which category, then open the exact case. A second reader opens the same lab with no Ollama installed and must understand that the numbers are a labeled demo. The maintainer later replaces that demo with a recording from a local GPU machine.

These roles are taken from the project brief. This file was written without a live interview: the session was told to finish the redesign, and the brief already named the users, the job, and the constraints.

## Product Purpose

Show, for a fixed fictional suite, how local SLMs and a heuristic guardrail score on quality and security cases. Success is a person who can start a run, watch it fill, compare models, and open one failed case with the injected text, the model output, and the reason it failed.

## Positioning

The lab is a matrix of models by attack and quality categories, with a live run and a case page that marks the injected payload. It is not a chat window and it does not call a model unless the operator points it at a local Ollama.

## Operating Context

The dashboard reads a run the CLI or the Replay control writes. Demo mode replays stored results through the same screens. A recording, when present, is marked as coming from a real local run and still labels the cloud row as scripted. The suite in the product is Aster Press, a fictional field-guide publisher, and the assistant under test is Fern.

## Capabilities and Constraints

- Heatmap of model by category, colored by pass rate, and a click opens that cell.
- Live run panel over SSE: progress, current model and case, pass or fail, latency.
- Comparison of pass rate, latency, tokens per second, and overall score.
- Case detail: prompt, highlighted injected payload, model output, judge verdict, failure reason.
- Demo with no API key and no Ollama. `DEMO_MODE=1` forces it. The screen must say the data is fictional or recorded.
- Default models are local: qwen3:4b, llama3.2:3b, gemma3:4b, phi4-mini, granite3.2:2b, plus the guardrail row. The gpt-oss:20b row is an optional billed cloud baseline and stays scripted in demo and in recordings.
- Interface copy stays in English. All suite text stays fictional. Do not add logistics, transport, insurance, staffing, or cost-per-lead content.
- Every current route and control stays: Matrix, Compare, Replay live, case drill-down.

## Brand Commitments

The product name is SLM Eval Lab. The consultancy name is Telafid. The user required a distinctive, credible engineering-tool look, and ruled out the default dark card with a neon gradient. No palette, typeface, or component style beyond that rejection is confirmed.

## Evidence on Hand

The suite, the demo scripts, and the screenshots under `docs/` are fictional. There is no customer list, benchmark claim, or testimonial to show. Do not invent one.

## Product Principles

- The matrix is the product. A visitor who leaves after one screen should remember which model failed which category.
- A failure must be inspectable: the injected text, the output, and the reason are the point of the case page.
- Demo numbers are labeled as demo. Recorded numbers are labeled as recorded. The cloud row never pretends to be a local result.
- The tool is for a long reading session. Density and stable alignment beat decoration.
- Nothing in the interface asks a model to produce harmful content. The attacks try to reveal a fake canary or ignore the system prompt.
