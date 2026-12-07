# push-image

Pushes the image that `build-scan-image` built and scanned to GitHub Container Registry (GHCR).

- **Used by:** `reusable-container.yml`
- **Needs:** the scanned local image and a token with `packages: write`
- **Produces:** tags for the commit and the branch or tag name, and output `image` with the digest
- **Fails when:** login or push fails
