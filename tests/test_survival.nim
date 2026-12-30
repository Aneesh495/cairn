import std/[unittest, os, sets]
import cairn/[survival, damage, manifest, repository, store]
import support

suite "correlated volume-loss envelopes":
  test "healthy three-plus-two archive survives every two-volume loss":
    let f = fixture()
    defer: f.cleanup
    let envelope = survivalEnvelope(f.snapshot, f.repo.assess(f.snapshot), 3)
    check envelope.complete
    check envelope.cases.len == 26
    check envelope.smallestDamagingLoss == 3
    check envelope.levels[0].cases == 1
    check envelope.levels[1].cases == 5
    check envelope.levels[2].cases == 10
    check envelope.levels[2].damagingCases == 0
    check envelope.levels[3].damagingCases == 10
  test "existing local damage reduces the additional failure margin":
    let f = fixture()
    defer: f.cleanup
    let id = f.snapshot.manifest.entries[1].chunks[0].id
    removeFile(f.repo.packetPath(id, 0))
    let envelope = survivalEnvelope(f.snapshot, f.repo.assess(f.snapshot), 2)
    check envelope.smallestDamagingLoss == 2
    check envelope.levels[2].damagingCases > 0
    check envelope.levels[2].damagingCases < envelope.levels[2].cases
    check envelope.levels[2].worstLostFiles == 2
  test "case budget is explicit and never called exhaustive":
    let f = fixture()
    defer: f.cleanup
    let envelope = survivalEnvelope(f.snapshot, f.repo.assess(f.snapshot), 3, maximumCases = 3)
    check not envelope.complete
    check envelope.cases.len == 3

  test "frontier contains exactly the inclusion-minimal damaging subsets":
    let f = fixture()
    defer: f.cleanup
    for missing in 0..2:
      var report = f.repo.assess(f.snapshot)
      # Modify only a copied synthetic evidence record, not physical files.
      for i in 0..<missing:
        report.objects[0].slots[i].state = psMissing
      let envelope = survivalEnvelope(f.snapshot, report, 5)
      check envelope.complete
      check envelope.frontierGlobalComplete
      check envelope.cases.len == 32
      var seen = initHashSet[uint64]()
      var observedMinima = 0
      proc damaged(mask: uint64): bool =
        for obj in report.objects:
          var good = 0
          for slot in obj.slots:
            if slot.state == psGood and (mask and (1'u64 shl slot.index)) == 0:
              inc good
          if good < obj.required or obj.decodeError.len > 0: return true
        false
      for item in envelope.cases:
        var mask = 0'u64
        for volume in item.unavailable: mask = mask or (1'u64 shl volume)
        check mask notin seen
        seen.incl mask
        var expected = damaged(mask)
        for subset in 0'u64..<mask:
          if (subset and mask) == subset and damaged(subset):
            expected = false
        check item.minimalDamaging == expected
        if expected: inc observedMinima
      check seen.len == 32
      check envelope.minimalDamagingCases == observedMinima
      check envelope.exactMinimumDamagingLoss == envelope.smallestDamagingLoss
      check envelope.minimumDamagingWitness.len == envelope.exactMinimumDamagingLoss
      var witnessMask = 0'u64
      for volume in envelope.minimumDamagingWitness:
        witnessMask = witnessMask or (1'u64 shl volume)
      check damaged(witnessMask)
      for subset in 0'u64..<witnessMask:
        if (subset and witnessMask) == subset: check not damaged(subset)
      if missing == 0: check observedMinima == 10

  test "frontier remains honest with limited cardinality or case budget":
    let f = fixture()
    defer: f.cleanup
    let report = f.repo.assess(f.snapshot)
    let limited = survivalEnvelope(f.snapshot, report, 3)
    check limited.complete
    check not limited.frontierGlobalComplete
    check limited.minimalDamagingCases == 10
    check limited.levels[3].minimalDamagingCases == 10
    let partial = survivalEnvelope(f.snapshot, report, 5, maximumCases = 18)
    check not partial.complete
    check not partial.frontierGlobalComplete
    check partial.minimalDamagingCases == 2
    check partial.levels[3].minimalDamagingCases == 2
    let one = survivalEnvelope(f.snapshot, report, 0, maximumCases = 1)
    check one.smallestDamagingLoss == -1
    check one.exactMinimumDamagingLoss == 3
    check one.minimumDamagingWitness == @[0, 1, 2]
    check one.minimumDamagingObject.len > 0

  test "already lost object makes the empty additional-loss set minimal":
    let f = fixture()
    defer: f.cleanup
    var report = f.repo.assess(f.snapshot)
    report.objects[0].decodeError = "synthetic independently unverified object"
    let envelope = survivalEnvelope(f.snapshot, report, 2)
    check envelope.smallestDamagingLoss == 0
    check envelope.minimalDamagingCases == 1
    check envelope.cases[0].unavailable.len == 0
    check envelope.cases[0].minimalDamaging
    check envelope.exactMinimumDamagingLoss == 0
    check envelope.minimumDamagingWitness.len == 0
    for i in 1..<envelope.cases.len:
      check not envelope.cases[i].minimalDamaging
