# Contributing

## Read first

- [context/driver.md](./context/driver.md): changing the driver's code under `scripts/`, or adding a type of experiment
- [index.md](./index.md): changing what an agent in a lab reads; it routes to every rule, workflow, and reference
- [context/verification/index.md](./context/verification/index.md): planning how a change will be verified, or verifying
  it

## Delivery

- **Landing**: pull request, with bypass. Maintainers push to `master` directly, since few people write here; everyone
  else opens a pull request.
- **History**: linear and rebased, so each commit is one complete change. GitHub does not protect `master`.
- **Required checks**: none, and no CI runs here. Whoever lands a change runs the checks first.

## Commit messages

Conventional Commits with the scope `winter-lab`.

## Checks

A change passes the verification methods in [context/verification/matrix.md](./context/verification/matrix.md) before it
lands. Those methods follow winter-canon's
[verifiability matrix](https://github.com/c5xlabs/winter-canon/blob/master/verifiability-matrix.md) convention, which
governs how a repository declares them.
