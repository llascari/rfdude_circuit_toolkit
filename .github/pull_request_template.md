<!-- Fill in every line; write "no" where that is the answer. -->

## What changed for the user
<!-- One or two plain sentences. Numbers with units; say baseband or converter for a sample rate. -->

## How it was checked
<!-- The tests you ran, and the results. What failed first, if anything. -->

## Not tested
<!-- Say what you did not check. -->

## Impact check
- [ ] Changes files outside the folder the user chose, or deletes files (`rmtree`, `unlink`, `os.remove`)?
- [ ] Sends data over the network, or starts another program (`subprocess`, `ssh`)?
- [ ] Reads or writes credentials, keys, or the fleet settings?
- [ ] Changes what a result or file contains (solver input, written design, number in a document)?
- [ ] Contains a real host name, address, home folder path, account or licence number?

If any answer is yes, say why in the description. Such a pull request gets a closer look (docs/review-routing.md).

## Sign-off
- [ ] Each commit has `Signed-off-by` (`git commit -s`).
