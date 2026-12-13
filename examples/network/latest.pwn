network 1 parcel.42

# A single build result goes to two reviewers.
node build checks.pass
wire 1 ci.42
source ci checks.pass notes
ci:1 + checks.pass "Run 28 passed"
ci:2 - ci:1 "The result was for a different branch"
ci:3 + !checks.pass "Run 29 failed on the release branch"
ci:4 - ci:3 "Test fixture repaired"
ci:5 + checks.pass "Run 30 passed on the release branch"

node qa qa.clear
use build as built
wire 1 qa.42
source lab device.pass
rule automatic qa.clear <- built
rule independent qa.clear <- device.pass
lab:1 + device.pass "Lab approved the device"

node release package.ready
use build as verified
wire 1 packaging.42
source packager package.signed
rule ready package.ready <- verified & package.signed
rule hold !package.ready <- !verified
packager:1 + package.signed "Package signature confirmed"

node coordinator ship
use release as packaged
use qa as tested
wire 1 delivery.42
rule go ship <- packaged & tested
rule stop !ship <- !packaged

# This separate handoff should stay current.
node docs guide.ready
wire 1 guide.42
source editor guide.ready typo
editor:1 + guide.ready "Migration guide reviewed"
editor:2 + typo "Typo in a draft for next month"

node support help.ready
use docs as guide
wire 1 help.42
rule ready help.ready <- guide
