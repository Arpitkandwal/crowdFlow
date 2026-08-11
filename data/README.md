# data/

This directory is a placeholder for real or sample crowd-video/image data, kept out of the
repository by default.

## `data/sample/`

Empty in this repository. If you add sample frames/clips for local testing of the real
detector adapter:

- Prefer short, clearly-synthetic or properly-licensed clips — do not commit real surveillance
  footage of identifiable people to a repository.
- Do not commit anything here that requires face recognition or identity storage to be useful
  — this system explicitly does not do either (see `docs/limitations.md`).
- Large files (video) should not be committed directly; use Git LFS or an external store and
  document the retrieval step here if you do add real sample data.

## Retention policy (documented, not automated in this MVP)

Per the brief's privacy requirements, a real deployment should:

- Process video locally where possible.
- Discard or blur raw frames once detections are extracted, unless `LOG_FRAMES_ENABLED=true`
  is explicitly set for a debugging session.
- Define a concrete retention window for any frames or detection logs that *are* kept, and
  enforce it (e.g. a scheduled cleanup job) — no such job is implemented in this MVP; this is
  a configuration point for a real deployment, not a built feature.
