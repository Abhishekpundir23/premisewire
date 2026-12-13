# Can a release review distinguish a stale citation from a wrong verdict?

In 18 synthetic comparisons, the earlier receipt went stale 14 times. Four of those changes left the verdict intact. A conventional job-by-job application and PremiseWire agreed with the fixture key in all 18 cases. Both readers had the same validated observations. This exercise tests the [pilot workflow](pilot-replay.md) and shows why a single workflow status can mislead a reviewer.

## Sample

The [fixture](../src/premisewire/pilot_demo.py) includes 20 pairs from one fictional repository. Two are excluded. One points at a different workflow and one differs from the expected commit. Each of the nine remaining runs contributes two adjacent pairs from three observations. The middle observation is shared. All pairs from a run stay together.

| Scope | Runs | Pairs | Supported | Refuted | Unknown | Changed verdict | Stale receipt | Stale with same verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 6 | 12 | 3 | 6 | 3 | 8 | 11 | 3 |
| Holdout | 3 | 6 | 3 | 0 | 3 | 2 | 3 | 1 |
| Combined | 9 | 18 | 6 | 6 | 6 | 10 | 14 | 4 |

The holdout omits refutations. We kept the assigned split and surface the missing outcome in the report. The small, authored sample tests implementation behavior. It cannot estimate performance in an unseen organization.

## Four ways to read the same comparisons

The [study](../experiments/pilot.py) stores the expected verdicts and receipt answers explicitly. A wrong pair has at least one incorrect field. False positives count supported predictions contradicted by that key. The last two columns separate each direction of citation error.

| Reader | Wrong pairs | Wrong verdicts | False positives / predicted positive | Stale called current | Current called stale |
| --- | ---: | ---: | ---: | ---: | ---: |
| Reuse prior verdict and receipt | 14 | 10 | 3 / 5 | 14 | 0 |
| Map workflow conclusion and compare mapped verdicts | 7 | 4 | 2 / 6 | 4 | 2 |
| Read required jobs directly | 0 | 0 | 0 / 6 | 0 | 0 |
| PremiseWire | 0 | 0 | 0 / 6 | 0 | 0 |

In `run-01-2` the rerun omits Build. Workflow success gives a false positive. In `run-02-2` all required jobs passed again, but the new attempt supplied different evidence. The old receipt must be refreshed. In `run-02-1` optional Docs failed while the two required jobs stayed unchanged. Checking only the workflow would send a current decision back for review.

To test the disagreement display, the study submits each shortcut’s predictions as a simulated review. Against the fixed key, the first has 24 incorrect fields and the second has ten. The report identified all 34 with no extra flags. A difference in an actual review requires investigation. An operator cannot conclude that the reviewer was wrong solely because both readers agree.

## Reproduce the study

From the checkout, run the command below. Omit `--details` for a summary. The detailed output includes both exclusions, the frozen digest, every labelled comparison and each field difference.

```sh
PYTHONPATH=src python3 -m experiments.pilot --details
```

The SHA-256 of the detailed UTF-8 output including the final LF is `1b032c2dc493c2ed17286a71d82d858746323725bf860c5f393297fc8d0ec45f`. The scripted exercise supplies zero human reviews or timing observations. The medians and time reduction remain null.

## Separate check on project CI

A private retrospective used 37 saved observations from ten successful runs of this project's four-job verification workflow. Each run was observed within one attempt. Repository, workflow, run and commit pins were checked against a separate workflow listing. The 27 adjacent comparisons produced 12 supported and 15 unknown verdicts. All ten verdict changes occurred as jobs finished. In another 15 comparisons the evidence changed while the verdict held. Two receipts stayed current. The application agreed throughout. A separate Node.js reader verified every individual comparison against the saved capture fingerprints.

These selected histories contain no failed runs, reruns or human labels. They test compatibility with real observations. The raw exports and reports remain local. Neither exercise establishes time savings, a correctness advantage over the job-by-job checker or demand for a paid service.
