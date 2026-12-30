from dataclasses import dataclass


@dataclass(frozen=True)
class Extraction:
    text: str
    context: str

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict) or set(data) != {'text', 'context'}:
            raise ValueError('Expected only text and context')
        if not all(isinstance(value, str) for value in data.values()):
            raise ValueError('Expected strings')
        text, context = ' '.join(data['text'].split()), ' '.join(data['context'].split())
        if not context:
            raise ValueError('没有读到原句，请重新截图或手动输入。')
        if text and (text not in context or text == context):
            text = ''  # Require manual selection instead of guessing.
        return cls(text, context)
