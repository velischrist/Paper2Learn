() => {
  // Independent benchmark measurements, not the generator's acceptance test.
  const opaque = color => color !== 'transparent' && !/rgba\([^)]*,\s*0(?:\.0+)?\)$/.test(color);
  const visible = (element, box = element.getBoundingClientRect()) => {
    if (box.width <= 0 || box.height <= 0 || box.right <= 0 || box.left >= innerWidth) return false;
    for (let node = element; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) return false;
      if (node !== element && ['hidden', 'clip'].includes(style.overflow)) {
        const parent = node.getBoundingClientRect();
        if (Math.min(box.right, parent.right) <= Math.max(box.left, parent.left) ||
            Math.min(box.bottom, parent.bottom) <= Math.max(box.top, parent.top)) return false;
      }
    }
    return true;
  };
  let textLength = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, parent = node.parentElement;
    if (!parent || parent.closest('script,style,template,.katex-mathml') || !node.textContent.trim()) continue;
    const range = document.createRange(); range.selectNodeContents(node);
    if ([...range.getClientRects()].some(box => visible(parent, box))) textLength += node.textContent.trim().length;
  }
  const drawnSvg = [...document.querySelectorAll('svg path,svg rect,svg circle,svg ellipse,svg line,svg polyline,svg polygon,svg text,svg image')].some(element => {
    if (element.closest('defs,clipPath,mask,symbol') || !visible(element)) return false;
    const style = getComputedStyle(element);
    return (style.fill !== 'none' && opaque(style.fill) && Number(style.fillOpacity) > 0) ||
           (style.stroke !== 'none' && opaque(style.stroke) && Number(style.strokeWidth.replace('px','')) > 0 && Number(style.strokeOpacity) > 0);
  });
  const drawnImage = [...document.images].some(img => img.complete && img.naturalWidth > 0 && visible(img));
  let canvasUnknown = false;
  const drawnCanvas = [...document.querySelectorAll('canvas')].some(canvas => {
    if (!visible(canvas) || !canvas.width || !canvas.height) return false;
    try {
      if (!canvas.getContext('2d')) { canvasUnknown = true; return false; }
      const sample = document.createElement('canvas'); sample.width = sample.height = 128;
      const context = sample.getContext('2d'); context.drawImage(canvas, 0, 0, 128, 128);
      return context.getImageData(0, 0, 128, 128).data.some((value,index) => index % 4 === 3 && value !== 0);
    } catch (_) { canvasUnknown = true; return false; }
  });
  const paintedCss = [...document.querySelectorAll('body *')].some(element => {
    if (element.closest('svg,canvas,script,style,.katex-mathml') || !visible(element)) return false;
    const style = getComputedStyle(element);
    return opaque(style.backgroundColor) || ['Top','Right','Bottom','Left'].some(side =>
      parseFloat(style['border' + side + 'Width']) > 0 && opaque(style['border' + side + 'Color']));
  });
  return {
    hasGraphic: drawnSvg || drawnCanvas || drawnImage || paintedCss,
    textLength,
    contentUncertain: canvasUnknown && !drawnSvg && !drawnCanvas && !drawnImage && !paintedCss && !textLength,
    overflow: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - innerWidth,
    mathPresent: !!document.querySelector('.katex,.katex-error'),
    mathErrors: [...document.querySelectorAll('.katex-error')].filter(element => visible(element))
      .slice(0, 5).map(element => (element.title || element.textContent).slice(0, 250)),
    svgMath: [...document.querySelectorAll('svg text')].filter(element => visible(element))
      .some(element => /\\[([]|\${1,2}[^$]+\${1,2}/.test(element.textContent)),
  };
}
