# Release posts

Every half hour, [a workflow](../.github/workflows/releases.yml) looks at the projects in [feeds.json](feeds.json) and posts
each new GitHub release to the Azazel Labs Discord: up to eight headlines from its notes, and a link to the rest.

- The headlines are the paragraphs that open in bold, in the order of the notes. Without any, they're the first items.
- A project with `gather` in `feeds.json` waits until it's been quiet for six hours, a day at most. Everything it
  released by then shares a post.
- A project with `notes` also gets a short "is out!" post in its general channel for each X.Y.0, once the page with its
  illustrated notes is up. A page that takes more than a week gets none.
- To add a project, add it to `feeds.json`. Its old releases aren't posted, unless you start the workflow by hand with
  a number under `backdate`. That only does something for projects `posted.json` doesn't have.
- `python releases/post.py --show Azazel-Labs/Ruin` prints the post for the newest release and sends nothing.
- `python -m unittest discover releases` runs the tests.
- GitHub skips most scheduled runs when it's busy. So each run waits out the timer of the `half-hour` environment,
  posts, and starts the next one. To stop it, disable the workflow. To start it again, enable it and run it by hand with
  `chain` ticked.
- The channels' addresses are secrets of this repo. So are the feeds for channels that not everyone can see.
