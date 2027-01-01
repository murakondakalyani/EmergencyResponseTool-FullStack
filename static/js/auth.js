const form = $("#authForm");
onSubmit(form, async (data) => {
  const result = await api(form.dataset.url, Object.fromEntries(data));
  location.href = "/" + result.role;
});
