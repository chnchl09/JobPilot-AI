import os

from waitress import serve

try:
    from backend.app import create_app
except ModuleNotFoundError:
    from app import create_app


app = create_app()


def main():
    serve(
        app,
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        threads=int(os.environ.get("WAITRESS_THREADS", "4")),
        ident="JobPilot",
    )


if __name__ == "__main__":
    main()
