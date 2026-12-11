import sys
from pathlib import Path

sys.dont_write_bytecode = True

from flask import Flask, render_template, request

from checks import review
from inventory import collect


app = Flask(__name__)


@app.route("/", methods=["GET", "POST"])
def home():
    findings = None
    error = None
    folder = ""

    if request.method == "POST":
        folder = request.form.get("folder", "").strip()

        try:
            if not folder:
                raise ValueError("Please enter a folder path.")

            root = Path(folder).expanduser().resolve(strict=True)

            if not root.exists():
                raise ValueError("The selected folder does not exist.")

            if not root.is_dir():
                raise ValueError("Please enter a valid folder path.")

            inventory = collect(root)
            results = review(inventory)

            findings = {
                "folder_name": root.name or str(root),
                "folder_path": str(root),

                # Existing checks
                "root": results.root_checks,
                "sizes": results.size_checks,
                "env": results.env_checks,
                "inventory": results.inventory,

                # New upgraded checks
                "tests": results.test_checks,
                "priorities": results.priorities,
                "review_note": results.review_note,

                # Dashboard summary
                "total_findings": len(results.priorities),
                "critical_count": sum(
                    item.priority == "CRITICAL"
                    for item in results.priorities
                ),
                "high_count": sum(
                    item.priority == "HIGH"
                    for item in results.priorities
                ),
                "medium_count": sum(
                    item.priority == "MEDIUM"
                    for item in results.priorities
                ),
                "low_count": sum(
                    item.priority == "LOW"
                    for item in results.priorities
                ),
            }

        except (OSError, RuntimeError, ValueError) as exc:
            error = str(exc) or "Could not scan this folder."

    return render_template(
        "index.html",
        findings=findings,
        error=error,
        folder=folder,
    )


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
    )