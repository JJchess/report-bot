# Record and review an update locally

[Back to README](../README.en.md) · [中文](quickstart.md)

The demo page, subtitles, and release notes are in Chinese. In Chromium, the script clicks **待审** (Pending), checks that only the two pending drafts remain, then clicks **全部** (All) and verifies that all four fictional drafts reappear. After installation, recording, import, and audit work offline. You don't need a model, a Feishu account, or permission to publish.

## 1. Install dependencies and record

Use Linux, Git, Python 3.12+, Node.js 20+, and npm. Install FFmpeg with libx264 and drawtext support, ffprobe, fontconfig, and the Noto Sans CJK SC font. The [recording guide](recording.md) includes installation commands for Debian and Ubuntu.

Run both steps in the same Bash shell. If you've already cloned the repository, start at its root and skip the first two lines.

```bash
git clone https://github.com/JJchess/report-bot.git
cd report-bot
demo=$(mktemp -d)
echo "${demo:?}"
(
  set -eu
  cd skills/record-update
  npm ci
  npx playwright install chromium
  npm run demo -- "$demo/out"
)
```

Open `$demo/out` to find the subtitled video `sample.mp4`, the clean video `sample-clean.mp4`, editable subtitles `sample.srt`, and release notes `sample.txt`.

If you only need the recording, stop here. You can install the [recording skill](../skills/record-update/SKILL.md) as a standalone directory and adapt the [example script](../skills/record-update/examples/record.mjs) to your product.

## 2. Import the recording and start the review page

The commands below create a temporary Git repository. The first commit is the baseline. The second adds the demo page and gets a local `v1.0.0` tag. The scan starts after `HEAD~1`, so the import attaches the recording to the second commit. The settings inside the parentheses apply only to this example. It leaves your product repository untouched, pushes no tags, and starts no bot.

```bash
(
  set -eu
  : "${demo:?}"
  umask 077
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
  unset GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS
  export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_DEFAULT_HASH=sha1
  export REPORT_REPO="$demo/repo" REPORT_REF=HEAD
  export REPORT_STATE="$demo/state" REPORT_PUBLIC="$demo/state/review"
  git init -q --template= "$REPORT_REPO"
  git -C "$REPORT_REPO" config user.name Demo
  git -C "$REPORT_REPO" config user.email demo@example.invalid
  git -C "$REPORT_REPO" commit -qm "Initial" --allow-empty
  cp skills/record-update/examples/demo.html "$REPORT_REPO/"
  git -C "$REPORT_REPO" add demo.html
  git -C "$REPORT_REPO" commit -qm "Filter drafts"
  git -C "$REPORT_REPO" tag v1.0.0
  python3 reporter.py scan HEAD~1
  python3 reporter.py import "$(git -C "$REPORT_REPO" rev-parse HEAD)" "$demo/out"
  python3 reporter.py audit 1.0.0
  python3 review.py --port 4177 --directory "$REPORT_PUBLIC"
)
```

## 3. Check the footage and files

Open [http://localhost:4177/](http://localhost:4177/). Compare the video with the keyframes, subtitles, and notes. Check the list after each click. Download `report.zip` for the four deliverables, keyframes, and `manifest.json`. The archived notes include the version number. The server listens only on `127.0.0.1`. Press Ctrl+C to stop it. The files remain in the temporary directory printed in step 1.

The terminal prints `v1.0.0 r0 OK` and a digest prefix when the first draft passes integrity checks. The read-only audit checks each revision’s files, subtitles, keyframes, and ZIP archive against the archive digest in the private queue. This relies on a trusted queue. Verify the recording’s source commit, the accuracy of the notes, and deployment status separately.
