"""Build an isolated static export and optionally publish it to the SAM Amplify app."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import boto3

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
BRANCH = "main"


def build(site: Path, outputs: dict[str, str], region: str) -> bytes:
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("Install Node.js with npm first.")
    shutil.copytree(
        FRONTEND, site,
        ignore=shutil.ignore_patterns(
            "node_modules", ".next", "out", ".env*", "*.tsbuildinfo", "*.zip", ".npmrc"
        ),
    )
    # The browser bundle needs only the four public identifiers.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "NEXT_PUBLIC_"))}
    env.update(
        NEXT_PUBLIC_API_URL=outputs["ApiUrl"],
        NEXT_PUBLIC_USER_POOL_ID=outputs["UserPoolId"],
        NEXT_PUBLIC_CLIENT_ID=outputs["ClientId"],
        NEXT_PUBLIC_AWS_REGION=region,
    )
    subprocess.run([npm, "ci"], cwd=site, env=env, check=True)
    subprocess.run([npm, "run", "build"], cwd=site, env=env, check=True)
    root = site / "out"
    if not (root / "index.html").is_file():
        raise SystemExit("Next.js did not create a static index.html. Check output: 'export'.")
    archive = site / "site.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for path in sorted(root.rglob("*")):
            if path.is_file() and not path.is_symlink():
                out.write(path, path.relative_to(root))
    return archive.read_bytes()


def publish(client, app_id: str, archive: bytes) -> None:
    target = {"appId": app_id, "branchName": BRANCH}
    job = client.create_deployment(**target)
    upload = Request(
        job["zipUploadUrl"], data=archive, method="PUT",
        headers={"Content-Type": "application/zip"},
    )
    try:
        with urlopen(upload, timeout=120):
            pass
    except URLError as exc:
        # Never echo the pre-signed URL.
        raise SystemExit(f"Archive upload failed ({exc.reason}). Retry with a fresh deployment.") from None
    target["jobId"] = job["jobId"]
    client.start_deployment(**target)
    print(f"Amplify deployment {job['jobId']} started.")
    for _ in range(120):
        status = client.get_job(**target)["job"]["summary"]["status"]
        if status == "SUCCEED":
            return
        if status in {"FAILED", "CANCELLED"}:
            raise SystemExit(f"Amplify status {status}. Check the job in the AWS console.")
        time.sleep(5)
    raise SystemExit("Still waiting after 10 minutes. Check the running job in Amplify Hosting.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stack", default="ripple")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--deploy", action="store_true", help="Publish the build to the main branch")
    args = parser.parse_args()
    session = boto3.Session(region_name=args.region)
    stacks = session.client("cloudformation").describe_stacks(StackName=args.stack)
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stacks["Stacks"][0]["Outputs"]}
    print("Target", outputs["WebUrl"])
    with tempfile.TemporaryDirectory(prefix="ripple-web-") as directory:
        archive = build(Path(directory) / "frontend", outputs, args.region)
    if not args.deploy:
        print(f"Built {len(archive):,} bytes. Dry run complete. Add --deploy to publish.")
        return
    publish(session.client("amplify"), outputs["AmplifyAppId"], archive)
    print("Deployed", outputs["WebUrl"])


if __name__ == "__main__":
    main()
