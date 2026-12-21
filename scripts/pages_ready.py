"""Wait briefly for the just-uploaded Pages artifact to appear in this run.

The deploy action queries a separate Actions service. Only the deploy action
can publish. Don't submit a second deployment if its outcome is uncertain.
"""

import json
import os
import subprocess
import time

DELAYS = (3, 4, 8, 12)


def listing():
    path = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}/artifacts"
    response = subprocess.run(
        ["gh", "api", f"{path}?name=github-pages&per_page=100"],
        capture_output=True,
        check=True,
        timeout=5,
    )
    items = json.loads(response.stdout)["artifacts"]
    if not isinstance(items, list):
        raise ValueError("Invalid artifact listing")
    return items


def wait_for(artifact_id, *, fetch=listing, pause=time.sleep):
    if not artifact_id.isdecimal() or int(artifact_id) < 1:
        raise ValueError("배포용 업로드 번호를 확인할 수 없습니다.")
    for delay in DELAYS:
        pause(delay)
        try:
            items = fetch()
        except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
            # The REST endpoint and Pages' internal listing can be available
            # independently. Avoid exposing the API response or credentials.
            continue
        for item in items:
            if not isinstance(item, dict) or str(item.get("id")) != artifact_id:
                continue
            if item.get("name") != "github-pages" or item.get("expired") is True:
                raise ValueError("이 실행의 배포 파일 이름 또는 만료 상태가 맞지 않습니다.")
            if (
                item.get("expired") is False
                and isinstance(item.get("size_in_bytes"), int)
                and item["size_in_bytes"] > 0
            ):
                return True
    # A public API delay should not disable the official deployment service.
    return False


if __name__ == "__main__":
    if wait_for(os.environ["PAGES_ARTIFACT_ID"]):
        print("이번 실행에서 업로드한 GitHub Pages 파일을 확인했습니다.")
    else:
        print("::warning::배포 파일 목록 조회가 지연돼 Pages 배포 단계에서 다시 확인합니다.")
