"""Firebase Cloud Functions (Python) entry point.

Firebase Hosting rewrites /api/** to the `api` function, which runs the same Flask app used locally.
The deployed function needs DATABASE_URL pointing at a database it can reach (see docs/deploy.md);
it cannot reach a database on your own computer.
"""
from firebase_functions import https_fn, options

from jobscanner.api import create_app

app = create_app(serve_web=False)


@https_fn.on_request(region="us-east4", memory=options.MemoryOption.MB_512, secrets=["DATABASE_URL"])
def api(req: https_fn.Request) -> https_fn.Response:
    with app.request_context(req.environ):
        return app.full_dispatch_request()
