# The driver's code

`scripts/` is the source root: `lab.py` and `report.py` are entry points, and everything else is imported by them. It
needs Python 3.11 and the standard library, plus PyYAML for a question bank.

## Layers

| Directory             | Holds                                                                                                | May import              |
| --------------------- | ---------------------------------------------------------------------------------------------------- | ----------------------- |
| `core/`               | Seams several modules share (git, winter, processes, the clock), errors, and small pure helpers      | nothing here            |
| `modules/<name>/`     | One feature: its model, pure rules, services, the settings it needs, and the seams it reaches out by | `core`, other modules   |
| `…/internal/`         | Adapters: the only code that runs a command, queries a database, or prints                           | `core`, modules         |
| `config/`             | The only code that reads configuration; derives each module's settings                               | `modules`, `core`       |
| `composition/`        | The only code that names an adapter; builds each service from its settings and seams                 | everything but `cli`    |
| `cli/`                | Arguments in, one service call, output and exit code                                                 | everything but adapters |
| `experiment_types.py` | The registry: one row per experiment type                                                            | `cli`, `composition`    |

- A service is a class that takes its settings and collaborators in its constructor. A free function is pure.
- A seam is a Protocol with an `I` prefix. Each adapter ends in a `_conforms_…` function, so the type checker proves it
  fits.
- A module declares the settings it needs in its `settings.py` and never sees the rest of `experiment.toml`.
- A failure raises `LabError` with a message for the person at the terminal. Only `cli/main.py` turns one into an exit.
- `LAB_LOG_LEVEL=INFO` logs what each service did, to standard error.

## Shared modules know no type

`modules/comparison/` and `modules/disclosure/` are experiment types. No other module names either, and neither names
the other. What a type decides reaches the shared services through three seams: `IExperimentType` (run and judge),
`ITrialAssessor` (judge one trial as it ends), and `IReportContent` (its numbers and figures). `BenchTraits` says how
its trial envs differ.

To add a type, write:

1. `modules/<type>/`, implementing the three seams.
2. `config/<type>_config.py`, deriving its settings.
3. `composition/<type>.py`, building its services.
4. `cli/<type>.py`, only if it adds flags or commands.
5. Its row in `experiment_types.py`, and its [doc](./experiment-types/index.md#adding-a-type).

## Checking a change

```sh
uvx ruff check . && uvx ruff format --check .
uvx pyright --pythonversion 3.11 scripts
uv run --with pytest --with pyyaml pytest tests
```

`tests/conventions/` holds the layers above to their imports. `tests/system/` runs the driver in a miniature lab with
real git and stand-ins for `winter` and the harnesses, so it costs nothing. `tests/unit/` covers the rules on their own.
