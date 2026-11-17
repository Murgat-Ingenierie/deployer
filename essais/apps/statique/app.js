const ht = document.getElementById('ht');
const taux = document.getElementById('taux');
const ttc = document.getElementById('ttc');

function calculer() {
  ttc.textContent = (Number(ht.value) * (1 + Number(taux.value) / 100)).toFixed(2) + ' €';
}

ht.addEventListener('input', calculer);
taux.addEventListener('change', calculer);
calculer();
