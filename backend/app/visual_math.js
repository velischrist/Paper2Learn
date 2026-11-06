/* Local HTML math rendering. Generated visual code may call renderMath(element). */
(() => {
  "use strict";
  const HTML_NAMESPACE = "http://www.w3.org/1999/xhtml";
  const ignored = "script,noscript,style,textarea,pre,code,option,template,math,"
    + ".katex,.katex-display,.katex-error,[data-math-ignore]";
  const processed = new WeakMap();
  const pending = new Set();
  let observing = false;
  let scheduled = false;
  const options = {
    delimiters: [
      { left: "$$", right: "$$", display: true },
      { left: "\\[", right: "\\]", display: true },
      { left: "\\(", right: "\\)", display: false },
      { left: "$", right: "$", display: false },
    ],
    // Auto-render catches ParseError and leaves that formula readable. Throwing
    // here also catches unknown commands, which KaTeX otherwise paints red inside
    // apparently successful output instead of producing a .katex-error node.
    throwOnError: true,
    trust: false,
    maxExpand: 1000,
    maxSize: 20,
    strict: "warn",
  };

  const eligible = (node) => {
    const parent = node.parentElement;
    return parent?.namespaceURI === HTML_NAMESPACE && !parent.closest(ignored);
  };

  function remember(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) processed.set(walker.currentNode, walker.currentNode.textContent);
  }

  function typeset(root) {
    if (!root || !root.isConnected) return;
    const nodes = [];
    if (root.nodeType === Node.TEXT_NODE) nodes.push(root);
    else {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) nodes.push(walker.currentNode);
    }
    for (const node of nodes) {
      if (!node.isConnected || !eligible(node)) continue;
      // Adjacent text nodes can split a delimiter. Process the complete run once.
      let first = node;
      while (first.previousSibling?.nodeType === Node.TEXT_NODE) first = first.previousSibling;
      const siblings = [];
      let sibling = first;
      while (sibling?.nodeType === Node.TEXT_NODE) {
        siblings.push(sibling);
        sibling = sibling.nextSibling;
      }
      if (siblings.every((item) => processed.get(item) === item.textContent)) continue;
      const source = siblings.map((item) => item.textContent).join("");
      const fragment = document.createDocumentFragment();
      fragment.appendChild(document.createTextNode(source));
      // Use KaTeX's delimiter parser without replacing any surrounding elements,
      // event listeners, or SVG nodes. HTML inside foreignObject remains eligible.
      let currentMath = "";
      const failures = new Map();
      renderMathInElement(fragment, {
        ...options,
        macros: {},
        preProcess(math) { currentMath = math; return math; },
        errorCallback(_message, error) {
          for (const delimiter of options.delimiters) {
            failures.set(delimiter.left + currentMath + delimiter.right, error.message);
          }
        },
      });
      // Each failed formula is its own text node in auto-render's result. Mark it
      // for validation and skip it on later updates, keeping its original source.
      for (const child of [...fragment.childNodes]) {
        const error = child.nodeType === Node.TEXT_NODE && failures.get(child.textContent);
        if (!error) continue;
        const fallback = document.createElement("span");
        fallback.className = "katex-error";
        fallback.title = error;
        fallback.textContent = child.textContent;
        child.replaceWith(fallback);
      }
      if (fragment.childNodes.length === 1 && fragment.firstChild.nodeType === Node.TEXT_NODE
          && fragment.textContent === source) {
        siblings.forEach((item) => processed.set(item, item.textContent));
        continue;
      }
      remember(fragment);
      siblings.slice(1).forEach((item) => item.remove());
      first.replaceWith(fragment);
    }
  }

  function collect(records) {
    for (const record of records) {
      if (record.type === "characterData") pending.add(record.target);
      else record.addedNodes.forEach((node) => pending.add(node));
    }
  }

  const observer = new MutationObserver((records) => {
    collect(records);
    if (!scheduled && pending.size) {
      scheduled = true;
      queueMicrotask(() => {
        scheduled = false;
        flush();
      });
    }
  });

  function flush() {
    if (observing) {
      collect(observer.takeRecords());
      observer.disconnect();
    }
    const roots = [...pending];
    pending.clear();
    try {
      roots.forEach(typeset);
    } finally {
      if (observing && document.body) {
        observer.observe(document.body, { childList: true, characterData: true, subtree: true });
      }
    }
  }

  window.renderMath = (element = document.body) => {
    // Explicit calls rescan their subtree. Automatic calls visit changed nodes only.
    if (element) pending.add(element);
    flush();
  };

  window.paper2learnMathReady = new Promise((resolve) => {
    const start = async () => {
      window.renderMath(document.body);
      observing = true;
      observer.observe(document.body, { childList: true, characterData: true, subtree: true });
      await document.fonts.ready;
      resolve();
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
    else start();
  });
})();
