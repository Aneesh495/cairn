import std/[unittest, sequtils, strutils]
import cairn/[erasure, prng, errors, gf256]

proc combinations(n, k: int): seq[seq[int]] =
  var current: seq[int]
  var answers: seq[seq[int]]
  proc collect(start: int) =
    if current.len == k:
      answers.add current
      return
    for i in start..<n:
      current.add i
      collect(i+1)
      current.setLen(current.len-1)
  collect(0)
  answers

suite "systematic erasure coding":
  test "every sufficient subset for small geometries":
    var rng = Prng(state: 0x51)
    for k in 1..5:
      for m in 1..3:
        let code = initCode(Geometry(data: k, parity: m))
        for length in [0, 1, k-1, k, k+1, 31, 256]:
          let data = rng.bytes(length)
          let all = code.encode(data)
          check all[0..<k].mapIt(it.bytes).join("")[0..<data.len] == data
          for subset in combinations(k+m, k):
            let shards = subset.mapIt(all[it])
            check code.decode(shards, data.len) == data
  test "randomized arbitrary order and maximum geometry":
    var rng = Prng(state: 0x52)
    for trial in 0..<200:
      let k = rng.bounded(16)+1
      let m = rng.bounded(32-k)+1
      let code = initCode(Geometry(data: k, parity: m))
      let data = rng.bytes(rng.bounded(1000))
      var all = code.encode(data)
      rng.shuffle(all)
      all.setLen(k)
      check code.decode(all, data.len) == data
  test "invalid geometries and shard sets reject":
    for g in [Geometry(data: 0, parity: 2), Geometry(data: 17, parity: 1),
              Geometry(data: 2, parity: 0), Geometry(data: 16, parity: 17)]:
      expect CairnError: discard initCode(g)
    let code = initCode(Geometry(data: 2, parity: 2))
    let all = code.encode("abc")
    expect CairnError: discard code.decode(all[0..0], 3)
    expect CairnError: discard code.decode(@[all[0], all[0]], 3)
    expect CairnError: discard code.decode(@[all[0], Shard(index: 9, bytes: "aa")], 3)
    expect CairnError: discard code.decode(@[all[0], Shard(index: 1, bytes: "a")], 3)
  test "nonzero padding is rejected":
    let code = initCode(Geometry(data: 2, parity: 1))
    var all = code.encode("abc")
    all[1].bytes[1] = 'x'
    expect CairnError: discard code.decode(all[0..1], 3)

  test "systematic fast path retains strict validation and arbitrary order":
    var rng = Prng(state: 0x938)
    for k in [1, 2, 4, 8, 16]:
      let code = initCode(Geometry(data: k, parity: k))
      for length in [0, 1, k-1, k+1, 65537]:
        let data = rng.bytes(length)
        let all = code.encode(data)
        let pristine = all
        for missing in 0..k:
          var chosen = all[missing..<k] & all[k..<k+missing]
          rng.shuffle(chosen)
          check code.decode(chosen, length) == data
        check all == pristine
    let code = initCode(Geometry(data: 2, parity: 2))
    let all = code.encode("abc")
    expect CairnError:
      discard code.decode(@[all[1], all[0], all[0]], 3)
    expect CairnError:
      discard code.decode(@[all[1], all[0], Shard(index: 2, bytes: "x")], 3)
    var padded = all
    padded[1].bytes[1] = 'x'
    expect CairnError:
      discard code.decode(@[padded[1], padded[0]], 3)

  test "nonstandard generator rows still use field inversion":
    var code = initCode(Geometry(data: 2, parity: 1))
    code.generator[0][0] = 2
    let scaled = char(mul(2, uint8('A')))
    let available = @[Shard(index: 0, bytes: $scaled),
                      Shard(index: 1, bytes: "B")]
    check code.decode(available, 2) == "AB"
    code.generator[0][0] = 0
    expect CairnError: discard code.decode(available, 2)

  test "mixed identity and scaled triangular rows match independent polynomial products":
    proc literalMul(a, b: uint8): uint8 =
      var x = int(a)
      var y = int(b)
      var answer = 0
      while y != 0:
        if (y and 1) != 0: answer = answer xor x
        y = y shr 1
        x = x shl 1
        if (x and 256) != 0: x = x xor 0x11d
      uint8(answer)
    var rng = Prng(state: 0x2a51)
    for trial in 0..<128:
      let k = 2 + trial mod 7
      var code = initCode(Geometry(data: k, parity: 1))
      let data = rng.bytes(k)
      for row in 1..<k:
        for col in 0..<row:
          code.generator[row][col] = uint8(rng.bounded(256))
        code.generator[row][row] = uint8(rng.bounded(255) + 1)
      var available: seq[Shard]
      for row in 0..<k:
        var value = 0'u8
        for col in 0..<k:
          value = value xor literalMul(code.generator[row][col], uint8(data[col]))
        available.add Shard(index: row, bytes: $char(value))
      rng.shuffle(available)
      check code.decode(available, data.len) == data
