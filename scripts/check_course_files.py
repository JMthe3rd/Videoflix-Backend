"""Verify that all supplied course infrastructure files remain unchanged."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {
    ".dockerignore": (
        "91e7e30602422144b51f2da358c7a9c491beaad5608c9c6d92fe6a43805cf842"
    ),
    ".env.template": (
        "4e51d59fcc120458c09a0ab8a681e6f664eca53ad6a4d3a83a89a51ecde9f32a"
    ),
    ".gitattributes": (
        "5d22d8985ccc311c6b76cb1e938534ed019726342e244442f3cccf44635ae0a1"
    ),
    "backend.Dockerfile": (
        "2c659d3f4f1d155320c118e91f3f13bb139b58189f8ca0844e0a2c7fe5072036"
    ),
    "backend.entrypoint.sh": (
        "349b88ada759f1bbab763bd7af412b6d8db719ca6cba7fcfc4a5a23312c436e8"
    ),
    "docker-compose.yml": (
        "5c783aa9f1686cd5945b71664f95c9a29d7578391ff34f615353d415f0890d8e"
    ),
    "nginx.conf": (
        "53c15c6441b07d91513fff57a8b4dd0921b00011290f07ff1e42d3fe339f37e7"
    ),
}


def main():
    """Compare local files with the SHA-256 digests of the original ZIP."""
    changed = [
        name
        for name, digest in EXPECTED.items()
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest
    ]
    if changed:
        raise SystemExit("Modified course files: " + ", ".join(changed))
    print("All seven supplied course infrastructure files: unchanged.")


if __name__ == "__main__":
    main()
