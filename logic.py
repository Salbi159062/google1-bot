from translate import Translator 
from collections import defaultdict

questions = {"What's your name?": "I'm AVEM. Here to assist you.",
             "How old are you?": "It's a difficult question..."}
class TextAnalysis:
    memory = defaultdict(list)
    def __init__(self, text, owner):
        TextAnalysis.memory[owner].append(self)

        self.text = text
        self.translation = self.__translate(self.text, "en", "spa")
        if self.text in questions.keys():
            self.response = questions[self.text]
        elif self.text.lower() in (key.lower() for key in questions.keys()):

            self.response = questions[self.text]
        else:
            self.response = "Ay em sori ne soriy?"
    def get_answer(self):
        res = self.__translate("I do not know how to help", "en", "spa")
        return res
    def __translate(self, text, from_lang, to_lang):
        try:
            translator = Translator(from_lang = from_lang, to_lang = to_lang)
            translation = translator.translate(text)
            if text == translation.lower():
                
                translator = Translator(from_lang = from_lang, to_lang = to_lang)
                translation = translator.translate(text)
            return translation 
        except:
            return "Translation Error"