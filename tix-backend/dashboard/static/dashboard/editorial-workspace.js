/* Progressive enhancement: checkboxes work without JavaScript. */
document.querySelectorAll('[data-event-picker]').forEach((picker) => {
  const boxes = Array.from(picker.querySelectorAll('input[type="checkbox"]'));
  const count = picker.querySelector('[data-event-count]');
  const update = () => { const selected = boxes.filter(box => box.checked).length;
    count.textContent = `${selected} of 30 events selected`;
    boxes.forEach(box => { box.disabled = selected >= 30 && !box.checked; });
  };
  picker.querySelector('[data-event-filter]').addEventListener('input', (event) => {
    const query = event.target.value.toLocaleLowerCase();
    picker.querySelectorAll('[data-event-option]').forEach(option => {
      option.hidden = !option.textContent.toLocaleLowerCase().includes(query);
    });
  });
  boxes.forEach(box => box.addEventListener('change', update)); update();
});
