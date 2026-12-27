# facebook-automation

Read and answer Messenger chats of your own Facebook account, and publish Reels, from the command line or through a small local HTTP API.
It drives the web page of Facebook itself in [Camoufox](https://github.com/daijro/camoufox), so it needs no API key.

| Command | What it does |
|---|---|
| `facebook-automation` | Messages: list chats, read, send, and a local HTTP service with new-message events |
| `facebook-publish` | Publishing: one video as a Reel of a personal profile, each request at most once |

> **Know the risk.** Facebook's terms restrict automated access. Facebook may ask for a verification, limit the account or suspend it. Use this only for your own account and at a human pace. It is not a tool for mass outreach: an account sends at most 40 messages a day unless you change that.

## Install

Needs Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/getting-started/installation/). macOS or Linux; on Linux also `xvfb`.

~~~sh
git clone https://github.com/suenot/facebook-automation
cd facebook-automation
uv sync --locked
uv run --locked python -m camoufox fetch
uv run --locked facebook-automation --version
~~~

Publishing also needs `ffmpeg` and `ffprobe`.

Dependencies are pinned in `pyproject.toml` and `uv.lock`: Camoufox 0.5.7, Playwright 1.60.0, [inbox-automation](https://github.com/suenot/inbox-automation) 0.3.4 and [metadata-automation](https://github.com/suenot/metadata-automation).

The two commands keep separate browser profiles, so sign in once for each one you use.

## Messages

### Sign in

~~~sh
uv run facebook-automation login --account main
~~~

A browser window opens. Sign in there; the password goes only to Facebook's page. Messenger then asks for the PIN of your end-to-end encrypted chats. Enter it, or choose to go on without restoring them: the window closes by itself after your answer. Without the PIN, older encrypted messages stay unreadable here.

### Command line

Every command prints one line of JSON to stdout; diagnostics go to stderr.

~~~sh
uv run facebook-automation accounts
uv run facebook-automation conversations --account main --limit 20
uv run facebook-automation messages --account main --conversation 100000000000002 --limit 20
uv run facebook-automation send --account main --conversation 100000000000002 --request-id hello-1 --text "Hello"
uv run facebook-automation status --account main --request-id hello-1
uv run facebook-automation logout --account main
~~~

| Exit code | Meaning |
|---|---|
| 0 | Done |
| 2 | Wrong input, or a sign-in is needed |
| 3 | Failed before anything was sent |
| 4 | The click on Send happened, but Facebook did not confirm it or the result could not be saved. Look at the chat; the same request is never sent again |

The id of an end-to-end encrypted chat starts with `e`: one person can have an encrypted chat and an ordinary one. `messages --before MESSAGE_ID` reads the messages before that one.

A `--request-id` names one message. Once the message has left, repeating the command returns the first result and does not send twice; a request that failed before that (exit code 3) is tried again. `send --dry-run` types the message, checks it, clears the field and does not click Send.

**Reading a chat marks it as read**, because Messenger does so for every chat that is opened. Listing chats and waiting for new messages open none. Typing shows "typing…" to the other person, in a dry run too.

### Local service

```sh
export FACEBOOK_AUTOMATION_TOKEN="$(openssl rand -hex 24)"
uv run facebook-automation serve --port 8802
```

The service keeps one headless browser open per account and listens on 127.0.0.1 only. Every request needs `Authorization: Bearer <token>`.

| Request | Answer |
|---|---|
| `GET /health` | `{status, version, core}` |
| `GET /accounts` | `{accounts: [{account, name, handle, status, error}]}`; status is `signing_in`, `starting`, `ready`, `signed_out` or `error` |
| `POST /accounts` | Opens a sign-in window for a new account: `202 {account, status}` |
| `POST /accounts/{account}/login` | Opens a sign-in window for an account that was signed out |
| `DELETE /accounts/{account}` | Deletes the session from this computer |
| `GET /accounts/{account}/conversations?limit=20` | `{conversations: [...]}`, latest first |
| `GET /accounts/{account}/conversations/{id}/messages?limit=20&before=MESSAGE_ID` | `{messages: [...]}`, newest first |
| `POST /accounts/{account}/conversations/{id}/messages` | Body `{text, request_id}`; answers `{status, message, error}` |
| `GET /events?after=CURSOR&wait=25` | Waits for new messages: `{events: [{account, conversation, message}], cursor, reset}`. `reset: true` means events may have been missed, so read the conversations again |

Errors are `{error: {code, message}}`. New messages are noticed by looking at the open list, which Messenger updates itself. An event therefore carries what the list shows: the text of the newest message, and for a picture or a file only that there is something. The message in the chat has the same id and says more.

[linkedin-automation](https://github.com/suenot/linkedin-automation), [x-automation](https://github.com/suenot/x-automation), [instagram-automation](https://github.com/suenot/instagram-automation) and the packages of other networks serve the same API.

### Settings

| Variable | Default | |
|---|---|---|
| `FACEBOOK_AUTOMATION_STATE_DIR` | `~/.local/state/facebook-automation` | Browser profiles and the send journal, readable only by you |
| `FACEBOOK_AUTOMATION_DAILY_SENDS` | `40` | Messages an account may send in 24 hours |
| `FACEBOOK_AUTOMATION_TOKEN` | | Secret for `serve` |

The journal keeps a digest of each message, not its text.

### Limits

Checked on the live site with a saved session: finding out who is signed in, listing chats, and reading ordinary and encrypted chats page by page. Groups, chats longer than one page of Messenger, encrypted chats restored with the PIN, and sending were so far checked only in the real browser against an invented page built like Messenger's.

What was not checked live still needs people with real accounts: [testers wanted](https://github.com/suenot/facebook-automation/issues/5).

Text messages in existing chats. A long message takes about a minute, because it is typed key by key. Attachments are listed by kind; they are not downloaded or sent. The list is the main one of Messenger: message requests, spam and archived chats, which Messenger keeps in separate folders, are not in it. Accept a request on Facebook first. Chats of Pages and Marketplace tools are not covered. An encrypted chat that this browser cannot read shows its messages without text.

## Publishing

`facebook-publish` publishes one finished local video as a **personal-profile Reel** through persistent Camoufox. It never targets a Page. A calling service supplies the account alias, file, audience, request ID and run time. Facebook documents [computer uploads and per-Reel Public audience selection](https://www.facebook.com/help/www/2862139500770200).

The Key West Reel was published through this CLI on the bound personal profile with Public audience and Add AI label enabled: https://www.facebook.com/reel/1114289364465915 . A cookie-free browser opened the exact URL and played the video.

The CLI, journal and controlled browser checks are implemented. Each account's current Facebook editor selectors require a visible acceptance run. The blank ui-contract.example.json is deliberately not a usable selector set: until accept-ui succeeds, publication stops with UI_NOT_VERIFIED before Post.

Set CAMOUFOX_EXECUTABLE_PATH only for an executable with the version.json of browser official/156.0.1-beta.34, the build paired with Camoufox 0.5.7. On Linux --headless uses a virtual display; macOS uses ordinary headless mode. Verify the browser in each target environment before unattended use.

### Bind a personal profile

--profile-url must be the exact canonical personal URL returned by Facebook's authenticated /me route, either a handle or profile.php?id=... . --display-name records the expected visible name for later editor checks. The alias is local; it does not select another Facebook identity.

To reuse an authorized Firefox session, provide its profile directory to login --import-firefox. This snapshots **only Facebook cookies** from cookies.sqlite with SQLite's online backup, seeds a separate Camoufox profile and checks /me inside Camoufox before binding the alias. Cookie values remain in memory and never enter stdout, diagnostics or Git. The command skips Firefox containers/partitions, rejects unsupported cookie schemas and a Camoufox profile already in use. It does not copy the entire Firefox profile: a newer Firefox profile can be incompatible with the pinned Camoufox engine.

~~~sh
uv run --locked facebook-publish login \
  --account personal --profile-url "$PERSONAL_PROFILE_URL" \
  --display-name "$PERSONAL_PROFILE_NAME" \
  --import-firefox "$FIREFOX_PROFILE_DIR"
uv run --locked facebook-publish accounts list
~~~

The importer needs read access to Firefox's profile and a consistent SQLite snapshot. If macOS denies access or Firefox holds an exclusive lock, it returns a sanitized error; it never copies an active DB and WAL separately. Firefox session-only cookies and local storage are not included, so /me verification can still require an ordinary visible Camoufox login. For that path, omit --import-firefox and complete sign-in or 2FA in the Camoufox window before pressing Enter in the terminal.

Each alias has its own persistent profile and stable device fingerprint. The profile lock covers login, UI acceptance, publication and reconciliation. A bound alias cannot silently switch to another profile. Existing state from the old Page-only release is rejected rather than reinterpreted as a personal profile. The new default state is .local/personal/; keep that directory and its journal together when moving or backing up the installation.

### Accept the current editor

Copy ui-contract.example.json to a private file, replace the target with the exact personal URL/name, and record selectors observed in the current Facebook editor. The adapter resolves `/me` both when opening the owned profile and immediately before Post; `profile_owner_marker` must prove control of that profile. The editor's caption, Public audience and final button selectors must resolve uniquely. The example's editor URL also requires live verification.

~~~sh
mkdir -p .local/personal
chmod 700 .local/personal
cp ui-contract.example.json .local/personal/facebook-ui.json
chmod 600 .local/personal/facebook-ui.json

uv run --locked facebook-publish accept-ui \
  --account personal --video /absolute/path/video.mp4 --privacy public \
  --metadata-file /absolute/path/metadata.json \
  --ai-generated \
  --ui-contract .local/personal/facebook-ui.json
~~~

accept-ui uploads a private validated copy, checks the actor, exact caption, Public audience, requested Add AI label state and final button actionability, then records a private screenshot. It **does not click Post**. `--ai-generated` enables the observed Add AI label switch and requires its checked state again immediately before Post. Preparation selectors cannot activate the final Post button, an associated label or another HTML form submit control. Unknown UI state fails before publication. The acceptance revision changes when identity or selector rules change. The CLI verifies Public for each Reel; it does not change the account's default audience.

### Publish from another service

~~~sh
uv run --locked facebook-publish publish-reel \
  --account personal --request-id word-quiz-a-miniature-001 \
  --video /absolute/path/video.mp4 --privacy public \
  --ai-generated \
  --metadata-file /absolute/path/metadata.json --timeout-seconds 1800

uv run --locked facebook-publish status \
  --account personal --request-id word-quiz-a-miniature-001
~~~

--caption-file is an alternative to --metadata-file; an omitted source means an empty caption. A metadata file must be a complete validated metadata-automation envelope with schema 1.0.0 or 2.0.0. The publisher uses platforms.facebook.caption exactly, without appending hashtags. Metadata never chooses the account, file, privacy or publication time. Public is required explicitly; a locked personal profile or unavailable Public option stops before Post. The AI flag is part of a new request's fingerprint; omitting it preserves the argument format of earlier journal records.

Every command emits one JSON object on one stdout line; diagnostics go to stderr. For publication, exit 0 means confirmed or cached published, 2 means invalid input or authentication, 3 means failure before Post, and 4 means the result after the submission boundary is uncertain. Results contain platform, account, request_id, status, post_url and error.

SQLite stores a unique (account, request_id) with the normalized arguments and SHA-256 of the uploaded private copy. The journal commits submitting before the **only** Post click. A timeout or lost confirmation afterward is uncertain; the same ID never clicks again. Confirmation looks for one new concrete /reel/ID on the bound profile's own Reels tab, then checks its author, exact caption and Public audience. status reads the journal without media or browser. A failed preflight may retry only with the same arguments and bytes.

After manually matching an uncertain Reel's personal author, video, caption and Public audience, reconcile its exact URL:

~~~sh
uv run --locked facebook-publish reconcile \
  --account personal --request-id word-quiz-a-miniature-001 \
  --post-url https://www.facebook.com/reel/123456789 \
  --confirm-matching-reel
~~~

reconcile never opens the editor or clicks Post. Do not create a new request ID to bypass an uncertain result.

### Local data and verification

Profiles, cookie-derived session data, journal and screenshots stay in Git-ignored .local/ with private permissions. Back up the whole state directory with all CLI processes stopped. Failure screenshots can contain personal information; clean old diagnostics manually. Neither cookies nor full DOM enter normal logs.

~~~sh
uv run --locked --group dev pytest -q
~~~

Contract tests cover JSON/exit codes, cookie snapshot filtering, account binding, journal transitions, one-click safety and metadata. Optional controlled Camoufox DOM tests use intercepted local pages; set FACEBOOK_TEST_CAMOUFOX_EXECUTABLE_PATH to the paired browser to run them. The live selector contract is accepted separately on each account. This local CLI has no documented server deployment.
