"""Command-line entry point for running the local CodeForge server."""

from __future__ import annotations

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local CodeForge coding agent.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: localhost only).")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="Enable development auto-reload.")
    args = parser.parse_args()
    uvicorn.run("codeforge.api:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
