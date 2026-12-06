# Multi-Format Export

After the reviewed master film is assembled, `production.exports` can create 16:9 landscape 1080p, 9:16 vertical 1080p and 1:1 square 1080p derivatives.

## Run
```bash
python -m production.exports build/final_film.mp4 \
  --output-dir build/exports --fit pad
```

Use `--profiles vertical_1080p` for one export. `--fit pad` preserves the entire frame and adds bars where needed. `--fit crop` fills the frame but center-crops; it marks the export plan for review because faces, action, titles and subtitles may be cut off. There is no automatic subject-aware reframing, platform upload or publication.
