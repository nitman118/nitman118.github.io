---
title: Maintenance Note Classifier
emoji: 🛠️
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Sorts technician notes into failure types (zero-shot NLP)
---

# Maintenance Note Classifier

The backend for the demo at https://nitishsingh.com/projects/maintenance-ai/.

A small FastAPI server that reads a free-text maintenance note, such as
"spindle making a grinding noise, bearing feels hot", and scores it against
failure types (mechanical wear, electrical fault, hydraulic leak and so on)
with a zero-shot classification model. Zero-shot means the model was never
trained on these labels: it judges how well the note supports the sentence
"This maintenance note describes a {label}." for each label.

## Endpoints

- `GET /` health check, returns the model name and default labels
- `POST /classify` with JSON `{"note": "...", "labels": ["optional", "list"]}`

```bash
curl -X POST https://nitman118-maintenance-note-classifier.hf.space/classify \
  -H "Content-Type: application/json" \
  -d '{"note": "Hydraulic oil dripping under press 3, pressure drops at end of stroke"}'
```

The source lives in the `hf-space/` folder of
[nitman118/nitman118.github.io](https://github.com/nitman118/nitman118.github.io)
and is pushed here by a GitHub Action.
