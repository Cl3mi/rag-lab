// Pick text: if "Use Docling" is on, the item is Docling's response (Markdown); otherwise it is
// the plain text from "Extract text". Either way, one item per PDF: {text, source, type}.
return $input.all().map((item) => {
  const doc = item.json.document;
  if (doc && typeof doc.md_content !== "string") {
    throw new Error(`Docling could not convert ${doc.filename ?? "a file"} (status: ${item.json.status ?? "unknown"})`);
  }
  if (doc && typeof doc.md_content === "string") {
    return { json: { text: doc.md_content, source: doc.filename, type: "pdf" } };
  }
  return { json: { text: item.json.text, source: item.binary?.data?.fileName, type: "pdf" } };
});
