# LaBot: Facilitating work in the Digital-Work Lab

## CLI

Run these commands in an empty directory:

```
# In an empty repository:
labot paper --init
labot paper --prep

labot thesis --submissions
labot thesis --register
labot thesis --grade

labot references consolidate paper.pdf --mailto g.wagner@fs.de

labot notes

# Initialize a confidential local editorial case
export EDITORIAL_DIR="$HOME/editorial"
labot editorial create

# Or provide case details directly
labot editorial create \
  --role AE_venue2026 \
  --submission-id JIN-26-0798 \
  --round R1 \
  --manuscript manuscript.pdf \
  --reviews-dir reviewer-files/ \
  --deadline '2026-12-15' \
  --reminder-days 7
```

Editorial cases and source files remain local. When a deadline is supplied,
LaBot creates `task.ics`; import it into Thunderbird Tasks to schedule the
reminder. Creating the file alone does not schedule a Thunderbird reminder.
New editorial cases are also symlinked into `~/workspace/action-office` (or
`$ACTION_DIR` when set). The ACTION directory must already exist.

## Peer reviews

Set `REVIEWS_DIR` to a private local directory. LaBot creates a dated review
folder with `review.md` and a deadline `task.ics`:

```sh
export REVIEWS_DIR="$HOME/reviews"
labot peer-review create

# Or provide all values directly (date-only deadlines default to 09:00 Europe/Berlin)
labot peer-review create \
  --manuscript-id ISFI-D-25-01014_R1 \
  --deadline '2026-12-15 17:00' \
  --reminder-days 7
```

The review template is retrieved from the public handbook. Manuscript and
review content stays in `REVIEWS_DIR`; no such content is sent over the
network. Import `task.ics` into Thunderbird Tasks to schedule the reminder;
generating the file alone does not schedule it.
New peer-review cases are also symlinked into `~/workspace/action-office` (or
`$ACTION_DIR` when set). The ACTION directory must already exist.

Work-in-progress:

```
labot status
```

For local tests with chatgpt (at the end of ./.bashrc):

```
export OPENAI_KEY="your_openai_api_key"
expport GITHUB_TOKEN="your_pat_token"
expport LABOT_PAT_TOKEN="labot_pat_token"
```

To test the repos a token has access to:

```
curl -H "Authorization: token <your_token>" https://api.github.com/user/repos
```

## GitHub actions

Labot also runs as a GitHub action in different repositories (in the `labot.yaml`, which requires repo and workflow rights)
The entrypoint is [`labot.repository.main()`](labot/repository.py).

**Paper repository**

- Checks `paper.md`, uses colrev-sync to update references

https://llmstxt.org/
https://llmstxt.org/intro.html
