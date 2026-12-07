// The question comes from the chat window (chatInput). A manual run ("Start", also used by the check) has none,
// so it asks a question only the sheet can answer: no model knows the mascot.
const DEFAULT_QUESTION = 'Wie heißt das Firmenmaskottchen?';
const asked = String($input.first().json.chatInput ?? '').trim();
return [{ json: { question: asked || DEFAULT_QUESTION } }];
