// The question comes either from the chat window (chatInput) or from "04 Evaluate" (question).
return $input.all().map((item) => ({ json: { question: item.json.chatInput ?? item.json.question } }));
