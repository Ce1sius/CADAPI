const assert = require("node:assert/strict");
const test = require("node:test");
const ModelHistory = require("../cadapi/history.js");

const documentAt = width => ({parameters: {width}});

test("undo and redo visit applied models, a new edit drops the redo branch", () => {
  const history = new ModelHistory();
  const [a, b, c] = [12, 16, 24].map(documentAt);
  history.reset(null, a);
  history.record(a, false);
  history.record(b, true);
  assert.deepEqual(JSON.parse(history.undo.at(-1).text), b);
  history.move("undo", c, true);
  assert.deepEqual(JSON.parse(history.redo.at(-1).text), c);
  history.move("redo", b, true);
  assert.deepEqual(JSON.parse(history.undo.at(-1).text), b);
  history.move("undo", c, true);
  history.record(b, true);
  assert.equal(history.redo.length, 0);
  assert.equal(history.undo.length, 2);
  history.reset();
  assert.equal(history.undo.length, 0);
  assert.equal(history.wasSaved(a), false);
});

test("the nearest 24 consecutive edits survive trimming", () => {
  const history = new ModelHistory();
  for (let width = 0; width < 80; width++) history.record(documentAt(width), true);
  assert.deepEqual(history.undo.map(entry => JSON.parse(entry.text).parameters.width),
    Array.from({length: 24}, (_, i) => 56 + i));
  for (let width = 80; width > 67; width--) history.move("undo", documentAt(width), true);
  assert.equal(history.undo.length + history.redo.length, 24);
  assert.deepEqual(JSON.parse(history.redo.at(-1).text), documentAt(68));
});

test("large documents retain live undo while session snapshots stay bounded", () => {
  const history = new ModelHistory();
  const large = {name: "x".repeat(600 * 1024)};
  history.record(large, true);
  assert.deepEqual(JSON.parse(history.undo.at(-1).text), large);
  assert.deepEqual(history.sessionState(true).undo, []);
  assert.equal(history.undo.length, 1);
  history.record(documentAt(30), true);
  assert.deepEqual(JSON.parse(history.sessionState(true).undo.at(-1).text), documentAt(30));
  history.reset({undo: [{}], redo: []});
  assert.deepEqual(history.undo, []);
});

test("saving sets the clean version for undo, redo and a restored tab", () => {
  const h = new ModelHistory();
  const a = documentAt(6), b = documentAt(8), c = documentAt(10);
  h.reset(null, a);
  h.record(a, false);
  h.markSaved(b);
  assert.equal(h.undo.at(-1).modified, true);
  h.move("undo", b, false);
  assert.equal(h.redo.at(-1).modified, false);
  const restored = new ModelHistory();
  restored.reset(JSON.parse(JSON.stringify(h.sessionState(true))));
  assert.equal(restored.wasSaved(b), true);
  assert.equal(restored.wasSaved(a), false);
  restored.record(a, true); // Branch after undo; the saved model leaves redo.
  const branch = restored.sessionState(true);
  assert.equal(branch.redo.length, 0);
  assert.deepEqual(JSON.parse(branch.baseline), b);
  restored.reset(branch);
  assert.equal(restored.wasSaved(b), true);
  restored.markSaved(c);
  assert.equal(restored.wasSaved(b), false);
  assert.equal(restored.wasSaved(c), true);
  assert.equal(restored.sessionState(false).baseline, undefined);
});
