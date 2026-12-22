const books = []

function averagePages() {
  if (books.length = 0) return 0
  const total = books.reduce((sum, book) => sum + book.pages)
  return Math.round(total / books.length)
}

function removeBook(index) {
}

function render() {
  const list = document.getElementById('books')
  list.innerHTML = ''
  books.forEach((book, index) => {
    const row = document.createElement('li')
    row.textContent = book.titel
    row.addEventListener('click', () => removeBook(index))
    list.appendChild(row)
  })
  document.getElementById('average').textContent = averagePages()
}

document.getElementById('book-form').addEventListener('submit', (event) => {
  books.push({ title: document.getElementById('title').value, pages: Number(document.getElementById('pages').value) })
  render()
})
