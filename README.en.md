<p align="center">
  <img src=".github/assets/report-bot.svg" width="264" alt="Report Bot">
</p>

<p align="center"><a href="README.md">简体中文</a> &nbsp;·&nbsp; English</p>

<p align="center">
  <strong>Record product changes and review them by Git version.</strong><br>
  Click a caption to replay a step. Compare the footage and release notes across drafts.
</p>

<p align="center">
  <a href="docs/quickstart.en.md">Quickstart</a> &nbsp;·&nbsp;
  <a href="https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/sample.zip">Download sample</a> &nbsp;·&nbsp;
  <a href="skills/record-update/SKILL.md">Recording skill</a> &nbsp;·&nbsp;
  <a href="docs/service.md">Background service</a> &nbsp;·&nbsp;
  <a href="docs/feishu.md">Feishu review</a>
</p>

<p align="center">
  <img src=".github/assets/review.gif" width="980" alt="Clicking captions in the v1.0.0 review page to replay a filter that narrows a list of four drafts to two and then restores all four">
</p>

## Record two clicks

The [example script](skills/record-update/examples/record.mjs) opens four fictional drafts in Chromium. It clicks **待审** (Pending) and checks the titles of the two remaining drafts. Then it clicks **全部** (All) and checks that all four drafts are back. The demo UI, captions, and release notes are in Chinese.

```js
cue('筛选稿件', '点「待审」，列表只保留还没审阅的两篇稿件。');
await wait(650);
await click(page.getByRole('button', { name: '待审' }), 1000);
assert.deepEqual(await page.locator('li:visible strong').allTextContents(), ['雨后潮间带', '海鸟迁徙图鉴']);
```

The [recording skill](skills/record-update/SKILL.md) works on its own. Each run produces two MP4s, one with captions and one without, an editable SRT file, and release notes in plain text. Follow the [quickstart](docs/quickstart.en.md) to record, import, and audit offline after setup. No model or Feishu account is required.

## Replay a step and compare drafts

Click **00:03 查看全部** (Show all) to play from just before the second click. Select **隐藏字幕** (Hide captions) to see the clean video at the same position. Each thumbnail comes from about 70% of the way through its caption, so it usually shows the result.

The first draft said the filter showed only pending drafts. The revision specifies **two**. Expand **对比第 1 稿和当前稿** (Compare draft 1 with the current draft) to play each video and read the notes side by side.

<p align="center">
  <img src=".github/assets/comparison.png" width="949" alt="The same recording in two drafts. The revised notes specify two pending drafts and two reviewed drafts.">
</p>

## Check the archives

Only the notes changed. Both videos and the SRT file have identical SHA-256 digests across revisions. Here is the actual audit output for the demo repository. The last column shows the first 16 characters of each ZIP’s SHA-256 digest.

```console
$ python3 reporter.py audit 1.0.0
v1.0.0 r0 OK 758d65ebdc2f9e75
v1.0.0 r1 OK 096e4ed659f3f854
```

[Download the revised sample.zip](https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/sample.zip) for the four files, two keyframes, and `manifest.json`. The private queue stays with the reviewer. The quickstart produces one draft, and a fresh recording will have its own digest.

<details>
<summary>What the audit checks</summary>

Each revision has a separate directory. The manifest records SHA-256 digests for the four files, caption start and end times, and keyframe timestamps. Running `python3 reporter.py audit` checks every archived revision without changing it. It verifies the files, captions, keyframes, and ZIP contents against the archive digest in the private queue. A failed check returns a nonzero exit code.

The audit relies on a trusted queue. Protect it separately from the review files. You still need to verify the source commit, the accuracy of the notes, and whether that version was deployed.

</details>

## Use your own project

| Goal | Getting started |
| --- | --- |
| Record a walkthrough | [Adapt the recording script](docs/recording.md) with your demo page, captions, mouse actions, and assertions. |
| Import an existing recording | Set `REPORT_REPO` and `REPORT_REF`, then run `python3 reporter.py scan`. Find the pending tagged commit with `python3 reporter.py status` and run `python3 reporter.py import SHA RECORDING_DIR`. |
| Automate recordings | Sign in to Codex CLI and set `REPORT_PREVIEW_CMD`. Run `python3 reporter.py work` for one job or `python3 resident.py` for a persistent worker. A [systemd timer or Git hook](docs/service.md) can trigger scans. |

### Optional Feishu review

[Feishu integration](docs/feishu.md) is off by default. Check your local archives first. **Enabling it also uploads existing completed recordings and sends them to the designated reviewer by direct message.**

1. Reply to a draft with feedback. The worker prepares a revision and keeps the earlier draft.
2. Enable `allow_publish` and designate one internal group. In the bound private chat, reply directly to the latest draft with just `approve` to authorize that item alone.
3. To enable [batch approval](docs/feishu.md#批量审批), also set `allow_batch` to `true` and restart the service. Only new commands count. Send `approve all` right after receiving a complete batch for one version. If the scope is unclear, the bot sends a private checklist or asks for the version. Reply directly to the latest checklist with `approve` to send only the listed drafts.
4. Run `python3 ivan.py audit 1.0.0` locally to check the draft digest, approval status, and delivery receipt. A receipt confirms only that Feishu accepted the message.

The bot checks its pinned Open ID before posting to the group. Changing its display name has no effect. Acknowledgments, replies from others, and model output cannot authorize delivery.

<details>
<summary>Git history and storage</summary>

The first scan starts at the current commit by default. To include earlier releases, specify an exclusive baseline with `python3 reporter.py scan v1.2.0`. Subsequent scans follow the local branch’s first-parent history and group work by increasing `vX.Y.Z` or `X.Y.Z` tags. Untagged commits wait for a release. Use a full SHA-1 repository with a distinct commit for each release. Sync the branch and tags as part of your release process.

`REPORT_REPO` defaults to the current directory and `REPORT_REF` to `HEAD`. Use a separate `REPORT_STATE` for each repository and branch pair. Its default is `~/.local/state/report-bot`. `REPORT_PUBLIC` defaults to `$REPORT_STATE/review` and must share a filesystem with its parent. Serve only the review directory on loopback. Keep private state, including change records and feedback, inaccessible to other users.

</details>

<details>
<summary>Automation and data isolation</summary>

The worker sends changes and related inputs to the configured model. It uses the current Codex model and `high` reasoning effort by default. Override these with `REPORT_MODEL` and `REPORT_EFFORT`. Each job uses a separate archive of the target commit. Feishu Q&A uses its own continuing conversation. Relevant recent direct messages and revision requests also go to the model.

The preview command runs in the archive’s `src/` directory. Use the supplied `PORT` and serve the demo and its resources from the same origin on `127.0.0.1`, starting at `/demo` or a subpath. After fixing a missing demo prerequisite, requeue the job with `python3 reporter.py retry SHA`.

Run only trusted projects and scripts with isolated demo data. Browser origin restrictions do not cover server scripts. Limiting the model’s workspace writes may still allow reads elsewhere. Use a dedicated system account, isolate production credentials, Feishu secrets, and personal files from the worker, and review model tools and network access before enabling automation.

</details>

<details>
<summary>Requirements and tests</summary>

Use Linux, Git, Python 3.12+, Node.js 20+, npm, FFmpeg with libx264 and drawtext support, ffprobe, fontconfig, and Noto Sans CJK SC. See the [quickstart](docs/quickstart.en.md) for setup. Run the following from the repository root. Tests use temporary repositories, mocked external services, and local media tools.

```bash
python3 -m unittest discover
(cd skills/record-update && node --test examples/record.test.mjs)
```

</details>

Report Bot and the standalone recording skill are available under the [Apache License 2.0](LICENSE).
