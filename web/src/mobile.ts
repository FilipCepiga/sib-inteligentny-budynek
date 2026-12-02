// Telefon: tabele z nagłówkiem wyświetlane jako listy kart (CSS w styles.css, tylko przy szerokości ≤ 700 px).
// Każda komórka dostaje atrybut data-label z tekstem nagłówka swojej kolumny.
function labelTables(root: ParentNode) {
  root.querySelectorAll<HTMLTableElement>('table.table').forEach((table) => {
    const heads = table.tHead?.rows[0]?.cells
    if (!heads) return
    const labels = Array.from(heads, (th) => th.textContent?.trim() ?? '')
    table.classList.add('labeled')
    Array.from(table.tBodies).forEach((tb) =>
      Array.from(tb.rows).forEach((row) =>
        Array.from(row.cells).forEach((td, i) => {
          const l = labels[i] ?? ''
          if (td.dataset.label !== l) td.dataset.label = l
        }),
      ),
    )
  })
}

export function startMobileTables() {
  let queued = false
  const run = () => {
    queued = false
    labelTables(document)
  }
  new MutationObserver(() => {
    if (!queued) {
      queued = true
      requestAnimationFrame(run)
    }
  }).observe(document.body, { childList: true, subtree: true })
}
