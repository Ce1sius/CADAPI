"use strict";

// Store applied documents only. Geometry, source drafts and the currently
// displayed document already live elsewhere and would exhaust tab storage.
class ModelHistory {
  static maxSteps = 24;
  static sessionCharacters = 512 * 1024;
  static memoryCharacters = 2 * 1024 * 1024;

  constructor() {
    this.reset();
  }

  reset(saved, cleanDocument = null) {
    this.undo = [];
    this.redo = [];
    this.cleanText = cleanDocument ? JSON.stringify(cleanDocument) : null;
    if (!saved || !Array.isArray(saved.undo) || !Array.isArray(saved.redo)) return;
    if (saved.undo.length + saved.redo.length > ModelHistory.maxSteps) return;
    const items = [...saved.undo, ...saved.redo];
    if (!items.every(item =>
      item && typeof item.text === "string" && typeof item.modified === "boolean"
    ) || items.reduce((size, item) => size + item.text.length, 0) > ModelHistory.sessionCharacters) return;
    this.undo = saved.undo.slice();
    this.redo = saved.redo.slice();
    this.cleanText ??= items.find(item => !item.modified)?.text ??
      (typeof saved.baseline === "string" ? saved.baseline : null);
  }

  static trim(undo, redo, limit) {
    let size = [...undo, ...redo].reduce((total, item) => total + item.text.length, 0);
    while (undo.length + redo.length > ModelHistory.maxSteps || size > limit) {
      const furthest = undo.length >= redo.length ? undo : redo;
      size -= furthest.shift().text.length;
    }
  }

  sessionState(currentIsModified) {
    // Keep the live history for large models even when tab storage is tight.
    // Trim the ends furthest from the cursor, never skip an intermediate edit.
    const undo = this.undo.slice(), redo = this.redo.slice();
    ModelHistory.trim(undo, redo, ModelHistory.sessionCharacters);
    const state = {undo, redo};
    if (currentIsModified && this.cleanText && ![...undo, ...redo].some(item => !item.modified)) {
      // An edit after undo can discard the saved version from the redo stack.
      state.baseline = this.cleanText;
    }
    return state;
  }

  append(stack, doc, modified) {
    stack.push({text: JSON.stringify(doc), modified});
    ModelHistory.trim(this.undo, this.redo, ModelHistory.memoryCharacters);
  }

  markSaved(doc) {
    this.cleanText = JSON.stringify(doc);
    for (const item of [...this.undo, ...this.redo]) item.modified = item.text !== this.cleanText;
  }

  wasSaved(doc) {
    return JSON.stringify(doc) === this.cleanText;
  }

  record(doc, modified) {
    this.redo.length = 0;
    this.append(this.undo, doc, modified);
  }

  move(direction, doc, modified) {
    this[direction].pop();
    this.append(direction === "undo" ? this.redo : this.undo, doc, modified);
  }
}

if (typeof module !== "undefined" && module.exports) module.exports = ModelHistory;
