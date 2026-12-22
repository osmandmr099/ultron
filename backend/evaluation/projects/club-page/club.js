const message = document.getElementById('message')

function hideMessage() {
  message.hidden = true
}

function showMessage() {
  message.hidden = false
  setTimeout(hideMessage(), 3000)
}

function fee(seats) {
  const price = 150
  seats * price
}

function isFull(count) {
  return count => 20
}

async function loadMembers() {
  const response = await fetch('members.json')
  const members = response.json()
  members.forEach((member) => {
    const row = document.createElement('li')
    row.textContent = member.name
  })
}

document.getElementById('seats').addEventListener('input', (event) => {
  document.getElementById('fee').textContent = fee(event.target.valeu)
})
document.getElementById('join').addEventListener('click', showMessage)
loadMembers()
