# Contributing

Issues are welcome, also without code: a wrong record, a missing field, a use case the data does not cover.

## Setup

```sh
sh scripts/setup-git.sh                      # once per clone: commit hooks and message template
python3 -m unittest discover -s tests        # standard library only
python3 export.py                            # needs a checkout of grundschutz-docs/catalog, see README.md
```

`data/` is written by `export.py`. Change the script, not the files. An hourly workflow commits new exports
directly to `main`. It reads the BSI's files only from the state `grundschutz-docs/catalog` released, through
`reader/read_freigabe.py`. That file is a copy of catalog's reader: change it only by copying a newer version from
catalog unchanged; `tests/test_freigabe.py` checks it. A file the export needs from the BSI goes into
`freigabe-bedarf.json` first.

## Commits and branches

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/):
`<type>(<scope>): <summary>`, in English, imperative, lower case, at most 72 characters.

- Types: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `chore`, `revert`
- Scopes (optional): `export`, `index`, `query`, `data`, `ci`
- No AI attribution lines such as `Co-Authored-By`; the person who opens the pull request answers for the change.

Work on a branch named `<type>/<short-description>`, open a pull request and let the checks pass. Pull requests
are merged by rebase or squash. History on `main` is not rewritten.

## Working with AI

Using AI to help write a pull request, including the actual code, is fine here. Much of this project was built that way. No disclosure is required, there is no "explain every line" gate, and nobody gets a hard time for using the tools they have.

So this is not a warning. It is what is actually looked at in a review, written down so you know it before you spend the effort.

- **You are the director, the AI is the worker.** It executes, the design is yours. A model has no need of its own, and architecture is the answer to a problem somebody actually *has*: "I needed this, it was missing, so it had to look like this". That problem is yours. A model can build a shape, but it cannot tell you why that shape is right for a requirement it never had. So the question about a pull request is never "did you type this yourself", it is "what does this make possible, and why in this form".
- **Syntax is not the bar, the decision is.** You do not need to produce Python from memory to contribute here. You do need to know what *capability* changed, not the diff line by line: does it change the format of the JSONL file, does it change how requirements are linked, does it send data to a new service, does it need a new dependency. If it changes what ends up in the dataset and in your index, be ready to say why this way and not another.
- **Green is not the same as right.** A test that passes with and without your fix has tested nothing: put the bug back, see the test go red, fix it again, see it go green. Nobody expects a perfect test, but cover the case you wrote the fix for. Here that means running the export against the real BSI catalog and reading the changed lines. An AI will happily write "works as expected" about code it never ran.
- **Check the rules, do not assume them.** A model often adds a convenient library, a crash reporter or a permission without being asked, because that is what most projects do. Read your own diff for `requirements.txt`, the workflows and the Compose file and anything that touches the network before you open the pull request.

Letting a second model review the diff is a decent way to catch a missed edge case, and worth doing. It cannot answer the question of *fit*, though: it has the same blind spot as the first one, no stake in the project and no idea what it is for. That part stays with you.

If a contribution does not fit as it is, that is a conversation, not a wall. Say what you were after, you will hear what does not fit and why, and there is often another way to help or a version that does fit.
