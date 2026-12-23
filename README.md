# ❄️ winter-lab

winter-lab measures what a change to your agents' setup really does. It is an extension for
[Winter](https://github.com/c5xlabs/winter) workspaces that runs the same work through two or more versions of a whole
workspace, changing one thing between them, and says whether the difference is bigger than the noise between identical
runs.

## ✨ Features

- **Compare anything your agents run on**: a rewritten instruction file, a different model or effort, another harness, a
  new prompt
- **Two kinds of experiment**: an A/B comparison asks which version does better at one step of real work, and a
  progressive-disclosure check asks whether agents find the document that holds an answer
- **Whole workspaces, cut from one commit**: every version is a complete workspace that differs from the others only in
  the thing you are testing
- **Trials that stay honest**: the lab checks that a session loads no instructions from outside its version, hides which
  version that is, and throws out a trial that changed its own workspace
- **A verdict against the noise**: quality and cost side by side for each version, with a control and repeated runs to
  show how much identical versions differ
- **Every session kept**: read any trial back as a transcript, with each tool call and its result
- **Reports to share**: findings, figures, and the limits of the data, as a web page and a PDF
- **Claude Code and OpenCode**: run trials in either, or compare one with the other

## 🚀 Installation & Setup

A lab is a workspace of its own, and it runs on the legacy Python Winter CLI. Winter Workspace, the current one, does
not have the commands the lab needs, so the workspace you study has to run on the legacy CLI too. You also need Python
3.11 or newer, [uv](https://docs.astral.sh/uv/) 0.13, the agent harness you want to test, and a Chromium-based browser
if you want reports as PDFs.

1. Get a workspace that carries the legacy CLI:

   ```sh
   git clone --branch python-cli https://github.com/c5xlabs/winter-workspace.git my-lab
   cd my-lab
   ```

2. Only if you have no `winter` command yet, run `./tools/winter-cli/install.sh`. It would replace the current
   [`winter`](https://github.com/c5xlabs/winter), which can run the legacy commands itself.
3. Run `winter init`, then put this in `.winter/config.toml`, with the workspace you want to study in place of
   `my-workspace`:

   ```toml
   enable-legacy-winter = true
   main_branch = "main" # of the workspace you study
   ports_per_env = 480  # room for the environments below

   [[standalone_repository]]
   name = "winter-lab"
   url = "git@github.com:c5xlabs/winter-lab.git"
   path = ".winter/ext/winter-lab"

   [[project_repository]]
   name = "my-workspace"
   url = "git@github.com:my-org/my-workspace.git"
   nested = true
   envs = 10
   ```

   `envs` is how many environments each version gets: one for checks, and one for each repeat of a trial.
   [Lab topology](./context/topology.md) says how to size the ports, and what the workspace you study must have.
4. In the workspace you study, set `enable-legacy-winter = true` too, and push it. An experiment has to start from a
   commit that has it.
5. Back in the lab, run `winter ws init`.

**Trials are real agent sessions.** They spend tokens, run without permission prompts by default, and can reach whatever
your shell can. [Isolation](./context/isolation.md) says what the lab keeps out and what it cannot.

## 🏔️ Quick start

From an agent session in the lab, describe what you want to know:

```text
/wl-design Does moving our testing rules out of CLAUDE.md change how often agents follow them?
```

That writes an experiment folder with its hypothesis, its versions, and what each trial is given. Then check it, run it,
and judge it:

```text
/wl-review <experiment>
/wl-run <experiment>
/wl-verdict <experiment>
```

`/wl-run` starts with a short check session, then tells you what the trials should cost and waits for your word before
it starts them. Two or three runs of each version prove the experiment works; a difference you can trust takes more.

## ⚙️ Configuration

Each experiment is one folder, and its `experiment.toml` names the workspace commit, the versions to compare, the model
and harness, and how many times to repeat. [Designing an experiment](./context/experiments.md) describes every setting,
and [Experiment types](./context/experiment-types/index.md) what each kind adds.

## 🧩 How it works

Each version under test is called an arm. The lab builds every arm from the same commit with the same extension
versions, applies what that arm changes, if anything, and lets Winter set it up as a workspace inside the lab. A trial
is one agent session in an arm.

An unchanged arm is the control. An A/B comparison adds a second, identical one, so the gap between the two shows the
noise, and a result only counts when it clears that. A progressive-disclosure check asks each question several times and
measures the noise from the repeats.

## Contributing

winter-lab is built by its maintainers and the agents they run. Ideas and suggestions are very welcome.
[CONTRIBUTING.md](./CONTRIBUTING.md) says how a change lands here.

## License

Source-available under the Functional Source License 1.1 (FSL-1.1-ALv2). Each version converts to Apache License 2.0 two
years after it is made available. See [LICENSE](./LICENSE).
