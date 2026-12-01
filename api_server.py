
"""ProtocolGuard Flask API server."""

from flask import Flask, jsonify, request
from core import Protocol

app = Flask(__name__, static_folder="frontend", static_url_path="")


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.post("/api/analyze")
def analyze():
    try:
        return jsonify(
            Protocol.from_dict(request.get_json(force=True)).analyze()
        )
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({"error": str(e)}), 400


if __name__ == "__main__":
    app.run(debug=True)
