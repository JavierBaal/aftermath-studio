# Example universe

[`salt-harbour/`](salt-harbour/) is a small fictional universe for trying Aftermath Studio without designing your own first: a fishing town where the lighthouse goes dark for one minute every night and the sea remembers what is said aloud.

It is a seed, not a working universe: the bible and character documents plus a `seed.yaml` with the starting canon (characters, relationships, facts and who knows them). `aftermath.canon.seed.seed_universe` turns it into a universe folder, and `python -m aftermath.harness.smoke` uses it to run a first real call to your provider.
