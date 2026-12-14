// Browser-side predicate. A completed list menu is navigation only in this exact,
// observed top-level Nexacro grid. No general final-action rule is relaxed.
export function completedListCell(el) {
  const doc=el.ownerDocument, win=doc.defaultView;
  if (!win || win !== win.top || win.location.origin !== 'https://klef.cbe.go.kr' ||
      !win.location.pathname.endsWith('/main.do')) return false;
  const base='mainframe.MainVFrameSet.TopFrame.form.pdvMegaMenu';
  const group=base+'.form.grdMega_A00AAB0103';
  const part=el.id?.match(/\.body\.gridrow_(\d+)\.cell_\1_0:text$/);
  if (!part || el.id!==group+part[0] || el.tagName!=='DIV' ||
      !el.classList.contains('nexacontentsbox') || el.children.length ||
      el.innerText.trim()!=='공람완료' || el.closest('button,a,input,form,dialog,[role="button"],[role="dialog"],[aria-disabled="true"],[aria-modal="true"],[contenteditable="true"]')) return false;
  const grid=doc.getElementById(group), menu=doc.getElementById(base);
  const cell=doc.getElementById(el.id.slice(0,-5));
  const header=doc.getElementById(group+'.head.gridrow_-1.cell_-1_0:text');
  if (!menu?.contains(grid) || !grid?.contains(header) || !grid.contains(cell) ||
      !cell?.classList.contains('GridCellControl') || !cell.contains(el) ||
      cell.innerText.trim()!=='공람완료' || header.innerText.trim()!=='공람') return false;
  const links=[...grid.querySelectorAll('div.nexacontentsbox[id$=":text"]')]
    .filter(n=>n.id.startsWith(group+'.body.gridrow_')).map(n=>n.innerText.trim());
  return links.filter(s=>s==='공람완료').length===1 && links.includes('공람대기') &&
    links.includes('공람이력') && el.getClientRects().length>0;
}
