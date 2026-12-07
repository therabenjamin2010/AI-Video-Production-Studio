# Film Delivery and Provenance Manifest

The delivery stage inventories the final film, audio masters, subtitle files, artwork and other deliverables. It records relative/absolute source paths, byte sizes, SHA-256 hashes, declared media type, role, model/source and operator-supplied license metadata.

## Input
```json
{
  "project": {"project_id": "film-001", "title": "The Last Light", "version": "1.0"},
  "assets": [
    {"asset_id": "film-master", "role": "film_master", "path": "build/final_film.mp4",
     "media_type": "video/mp4", "license": "operator-confirmed",
     "source": "local production", "model": "local open model"}
  ]
}
```

## Run
```bash
python -m production.delivery examples/delivery-manifest.template.json \
  --base-dir . --output build/delivery_manifest.json
```

All asset paths are resolved against `--base-dir` and must remain inside that project root. Absolute paths are accepted only when they resolve inside the root; parent traversal and symlinks targeting files outside the root are recorded as blocking errors and are never hashed. Missing files block release. Missing license declarations create warnings. A clean manifest only means files are present and metadata fields were supplied; it is not a legal opinion, ownership check, automated copyright clearance or approval to publish. Human release approval and platform-specific exports remain separate.
