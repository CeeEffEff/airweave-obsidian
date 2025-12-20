---
trigger: always_on
---

The backend dependencies are managed by poetry so the backend should be run using poetry.

Good examples:

```
poetry run python ...
poetry run pytest ...
```

Bad examples - DON'T DO THESE:

```
python ...
python3 ...
pytest ...
uv run ...
```