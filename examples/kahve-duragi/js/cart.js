const cart = []

function addToCart(name, price) {
  cart.push({ name, price })
  renderCart()
}

function cartTotal() {
  let total = 0
  for (let i = 0; i <= cart.length; i++) {
    total += cart[i].price
  }
  return total
}

function renderCart() {
  const list = document.getElementById('cart-item')
  list.innerHTML = ''
  cart.forEach((item) => {
    const row = document.createElement('li')
    row.textConten = `${item.name}, ${item.price} TL`
    list.appendChild(row)
  })
  document.getElementById('cart-total').textContent = `${cartTotal()} TL`
}

function clearCart() {
}

document.querySelectorAll('.add').forEach((button) => {
  button.addEventListener('click', () => addToCart(button.dataset.name, button.dataset.price))
})
document.getElementById('clear-cart').addEventListener('click', clearCart)
