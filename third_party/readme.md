# Third-party components

- [RoboICL](https://github.com/Mosi-AI/RoboICL): the first ICL method, checked out as `RoboICL/` at `07d6e1c5387710e2de9240724b0015bbf0c95c6e`. See `roboicl.lock.json` and the Git submodule entry. Upstream-owned source is unchanged and retains its [MIT license](RoboICL/LICENSE).
- [RoboDojo](https://github.com/robodojo-benchmark/RoboDojo): native simulator and evaluator, reached through RoboICL's pinned dependency set in this integration. Do not install a second, independently selected RoboDojo revision into this path.

Initialize with `git submodule update --init --recursive`. RoboICL also pins XPolicyLab, IsaacLab and cuRobo. Their licenses and installation requirements remain upstream-owned; datasets, weights and generated runs are external to this repository.

The separate RPent integration branch can coexist with `third_party/RoboICL`; this method does not replace or modify RPent.
