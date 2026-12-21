<p align="center">
  <img src=".github/assets/report-bot.svg" width="264" alt="Report Bot">
</p>

<p align="center">
  <strong>Turn Git releases into short demos and release notes. Review them in Feishu and choose what goes to your team.</strong>
</p>

<p align="center">
  <a href="README.md">简体中文</a> &nbsp; <a href="#feishu-walkthrough">Feishu walkthrough</a> &nbsp; <a href="#architecture">Architecture</a> &nbsp; <a href="#guided-setup">Guided setup</a> &nbsp; <a href="skills/record-update/SKILL.md">Recording skill</a>
</p>

<p align="center">
  <img src=".github/assets/release-story.png" width="920" alt="A v1.0.0 Git tag feeds a recorder. A click filters four rows down to two. The recording, captions and release notes are archived together.">
</p>

1. **Review in Feishu.** Reply to the clip and notes in your DM to request a revision.
2. **Stay in one session.** Ask what changed, then “Did you send it?” The same thread resumes after a restart.
3. **Review video and text together.** Replay a caption, compare drafts and approve one item or a batch.
4. **Keep reports consistent.** Each entry names the version, change type and feature, then pairs actions with results.

## Feishu walkthrough

The first draft leaves out how many items the filter shows. The reviewer asks for the counts, checks the revised notes and replies to that message with `approve`.

<p align="center">
  <a href="https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/feishu-review.mp4"><img src=".github/assets/review.gif" width="804" alt="A reviewer plays a clip in a Feishu DM, requests the counts, approves the revision and receives a delivery receipt."></a>
</p>

<p align="center">
  <a href="https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/feishu-review.mp4">Watch the full demo (22 seconds, Chinese captions)</a>
</p>

This reconstruction uses a redacted Feishu interface and the public sample. Messages and delivery receipts are simulated locally. Here is the approved copy in English.

> **v1.0.0 | Update | Filter pending drafts**
>
> 1. Click **Pending** to show just the two drafts awaiting review.
> 2. Click **All** to bring back the two reviewed drafts.

[Download the filter demo](https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/sample.zip) &nbsp; [Read the script](skills/record-update/examples/record.mjs) &nbsp; [Record it yourself](docs/quickstart.en.md)

## Architecture

<p align="center">
  <a href=".github/assets/architecture.en.svg"><img src=".github/assets/architecture.en.svg" width="980" alt="A local tag queues a recording in a separate source snapshot. The archive feeds a Feishu DM. Edits return to recording. Approved drafts go to a verified group. The Q&amp;A session is read-only."></a>
</p>

- **Recording.** The service groups commits and diffs by Git tag. Each recording runs in a fresh snapshot of that version. Codex uses Playwright to operate the demo and check the result. FFmpeg renders the videos.
- **Review.** The bot interprets your message in the context of the cited draft and active batch. Edits produce a new draft for the same release. Questions resume the same read-only Codex thread with recent DMs, relevant drafts and delivery records.
- **Delivery.** After approval, the bot verifies identities, the current draft, file digests and the target group. It saves the receipt on success and pauses the batch if the outcome is uncertain.

## Guided setup

On Linux with Node.js 20+, npm and Python 3.12+, run this from the Report Bot source directory. The sample opens a local viewer without signing in or scanning a project.

```bash
npx --yes "file:$PWD" demo
```

Once published to npm, the equivalent command is `npx create-report-bot@latest demo`.

Open the URL printed in the terminal. Click **00:03 查看全部** to replay the second click. Toggle captions to switch between videos at the same position. Press Ctrl+C to stop the demo.

### Connect your project

Background recording also needs Git, systemd user services, FFmpeg and Chinese fonts. Check the [recording requirements](docs/recording.md), then run this in the project you want to track. Replace `$HOME/report-bot` with the path to your checkout or local `.tgz` package.

```bash
npx --yes "file:$HOME/report-bot"
```

Once published to npm, run `npx create-report-bot@latest`.

1. **Choose a review workflow.** Keep recordings local, receive private Feishu drafts, or enable delivery to a specific internal group after approval.
2. **Confirm the project and branch.** The wizard detects a root `preview:demo` script. Otherwise, supply an offline command that serves an isolated demo at `127.0.0.1:$PORT/demo` from a Git archive.
3. **Follow the links in the terminal.** The wizard installs missing tools and guides you through Codex sign-in. For Feishu, grant the requested permissions and DM the bot a one-time pairing code. Pass `--app-id cli_…` to use an existing dedicated app.
4. **Sync your next release.** The first scan starts at the current tip. The service checks the local branch every five minutes. Your release process needs to sync the branch and its `vX.Y.Z` tags to this machine.

> **Check existing recordings before enabling Feishu.** The bot also uploads previously completed clips and sends them to the paired reviewer. Group delivery and batch approval have separate switches.

Append `--dry-run` to inspect the project, `status` to check the service and queue, or `review` to open the local viewer. See [service setup and recovery](docs/service.md) and [Feishu pairing](docs/feishu.md). The wizard and these two guides are in Chinese.

## Review a batch in Feishu

Use the commands below in your private chat with the bot. The Chinese examples are ready to paste.

| Message | Result |
| --- | --- |
| `待审` | List drafts awaiting review. |
| `把 1.0.0 的视频发给我审阅` | Resend the completed clips and notes for version 1.0.0 to your DM. |
| Reply to the latest draft with `把第一句改短` | Shorten the first sentence. The bot keeps the original and sends you the revision. |
| Reply to the latest draft with `approve` | Approve only that draft. |
| `只发第 1、3 条` or `除了第 2 条其他都发` | With batch approval enabled, send items 1 and 3, or all except item 2, from the most recent batch for one version. |

With group delivery and [batch approval](docs/feishu.md#批量审批) enabled, a plain `approve` works immediately after a single unambiguous draft. For multiple drafts, `approve all` applies to the current batch. If the scope is unclear, the bot lists candidates or asks for a version. An acknowledgement such as `收到` leaves the drafts pending.

Send edits and approvals as text. Only the paired reviewer can authorize group delivery. **Model answers, group messages and outdated drafts cannot authorize a send.**

## Inside a report

Use `Debug` for a fix, `Update` for a feature change and `BigBang` for a new capability or major change to a workflow. Each archive includes two MP4 files (captioned and clean), editable SRT captions, plain-text notes, keyframes and a manifest with checksums.

In the local viewer, expand **对比第 1 稿和当前稿** to play the two recordings side by side. Only the notes changed in this example. The revision specifies **two**.

<p align="center">
  <img src=".github/assets/comparison.png" width="949" alt="Two drafts show identical footage. The revised notes specify two pending drafts and two reviewed drafts.">
</p>

<details>
<summary>Verify archives and delivery receipts</summary>

From the source directory, substitute the version you want to check. The first command checks files, captions, keyframes, the manifest and the ZIP. The second checks review and group delivery records.

```bash
python3 reporter.py audit 1.0.0
python3 ivan.py audit 1.0.0
```

Only the sample notes changed. Both videos and the captions kept their SHA-256 digests. The ZIP digest prefixes are `758d65ebdc2f9e75` and `096e4ed659f3f854`. Auditing relies on a trusted private queue. A receipt confirms that Feishu accepted the message. Verify deployment separately.

</details>

<details>
<summary>Use the recording skill on its own or import a clip</summary>

The [recording skill](skills/record-update/SKILL.md) works independently. The [example script](skills/record-update/examples/record.mjs) checks which two titles remain after the click.

```js
cue('筛选稿件', '点「待审」，列表只保留还没审阅的两篇稿件。');
await wait(650);
await click(page.getByRole('button', { name: '待审' }), 1000);
assert.deepEqual(await page.locator('li:visible strong').allTextContents(), ['雨后潮间带', '海鸟迁徙图鉴']);
```

To import a recording, set `REPORT_REPO` and `REPORT_REF`, then run `python3 reporter.py scan`. Find the pending tagged commit with `python3 reporter.py status` and run `python3 reporter.py import SHA RECORDING_DIR`. See the [complete walkthrough](docs/quickstart.en.md).

</details>

<details>
<summary>Scan scope and data access</summary>

The wizard tracks one full SHA-1 repository and one local branch per system account. Scans follow first-parent history and group changes by increasing `vX.Y.Z` or `X.Y.Z` tags. Untagged changes wait for a release. To include earlier releases, use `python3 reporter.py scan v1.2.0` as the first scan to start **after** that tag.

Manual runs default to the current directory for `REPORT_REPO` and `HEAD` for `REPORT_REF`. Use a separate `REPORT_STATE` for each repository and branch. The default is `~/.local/state/report-bot`. Keep `REPORT_PUBLIC` (default `$REPORT_STATE/review`) on the same filesystem as its parent. Serve the review directory only on localhost and protect the private state containing diffs and messages.

Automated production and Q&A send relevant code changes, DMs and feedback to the configured model. The defaults are your current Codex model and `high` reasoning effort. Set `REPORT_MODEL` and `REPORT_EFFORT` to override them. Use a dedicated system account, trusted scripts and isolated data. Keep production credentials, Feishu secrets and personal files out of the worker's reach. Browser origin checks do not constrain server scripts.

The preview command runs in the archive's `src/` directory. After restoring missing dependencies or demo data, requeue a job with `python3 reporter.py retry SHA`.

</details>

<details>
<summary>Development and tests</summary>

Install dependencies using the [quickstart](docs/quickstart.en.md). Run these commands from the repository root. Tests use temporary repositories, mocked external services and local media tools.

```bash
python3 -m unittest discover
(cd skills/record-update && node --test examples/record.test.mjs)
```

</details>

Report Bot and its standalone recording skill are available under the [Apache License 2.0](LICENSE).
