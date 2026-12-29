const slides = [...document.querySelectorAll(".slide")];
const dots = [...document.querySelectorAll(".dot")];
let index = 0;
function selectSlide(n) {
  index = (n + slides.length) % slides.length;
  slides.forEach((s, i) => {
    s.hidden = i !== index;
    dots[i].classList.toggle("chosen", i === index);
  });
}
dots.forEach((d, i) => (d.onclick = () => selectSlide(i)));
document
  .querySelectorAll(".arrow")
  .forEach((btn, i) => (btn.onclick = () => selectSlide(index + (i ? 1 : -1))));
document
  .querySelectorAll("form[data-confirm]")
  .forEach((form) => (form.onsubmit = () => confirm(form.dataset.confirm)));
document
  .querySelectorAll(".toast")
  .forEach((t) => setTimeout(() => t.remove(), 2800));
const chooser = document.querySelector("#choose-list");
if (chooser)
  chooser.onchange = () => (chooser.form.action = "/list/" + chooser.value);
