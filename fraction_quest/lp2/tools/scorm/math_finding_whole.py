"""The 12 problems of "Dividing Fractions Practice: Finding the Whole" (Gochiz, Grade 6 Unit 4 Lesson 11,
2026-12-17), each solved three ways, as one math-steps set (user request 2026-12-16).

The worksheet has three families of four problems:

- book (1, 4, 7, 10): a fraction of a book is some pages; how many pages in the whole book? (30 ÷ 2/5)
- fence (2, 5, 8, 11): some gallons painted a fraction of a fence; gallons for the whole fence? (3/2 ÷ 3/5)
- wall (3, 6, 9, 12): some liters covered a mixed number of signs; liters for 1 sign? (3 ÷ 9/4)

and three ways: 1, the bar (how much in one part, then the whole); 2, the reciprocal rule; 3, balance the equation.
Problem 1 is the hand-written Marcus files (``math_problems/g6_u4_finding_whole_p1*.json``) without their "try one on
your own" step, since the other problems are the practice. The first fence and wall problems (2 and 3) get every
step; problems 4 to 12 get the same ways in fewer steps, so a student who learned the steps is not walked through all
of them twelve times. Every answer and every predictable wrong answer is computed here with ``Fraction``; each wrong
answer gets the hint for its mistake.

    python -m tools.scorm.math_finding_whole --dump out.json   # the whole set, readable
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from fractions import Fraction as Fr
from pathlib import Path

from tools.scorm import math_steps_package as msp

SET_ID = "g6_u4_finding_whole_set"
UNIT_ID = "g6_math_u4"
HAND = "g6_u4_finding_whole_p1"

# (number, family, name, he/she, dividend D, divisor F, the object for walls, the worksheet's options, right option)
# book: D pages are F of the book. fence: D gallons painted F of the fence. wall: D liters covered F objects.
TABLE = [
    (1, "book", "Marcus", "he", Fr(30), Fr(2, 5), None, [12, 48, 75, 42], 2),
    (2, "fence", "Lena", None, Fr(3, 2), Fr(3, 5), None, [Fr(3, 5), Fr(9, 10), Fr(5, 2), Fr(3, 2)], 2),
    (3, "wall", "Tomas", "he", Fr(3), Fr(9, 4), "sign", None, None),
    (4, "book", "Ana", "she", Fr(60), Fr(3, 4), None, [80, 45, 75, 105], 0),
    (5, "fence", "Owen", None, Fr(7, 3), Fr(7, 8), None, [Fr(8, 3), Fr(7, 8), Fr(49, 24), Fr(7, 3)], 0),
    (6, "wall", "Ivy", "she", Fr(4), Fr(8, 3), "window", None, None),
    (7, "book", "Priya", "she", Fr(28), Fr(4, 7), None, [16, 40, 44, 49], 3),
    (8, "fence", "Kai", None, Fr(6, 5), Fr(3, 4), None, [Fr(3, 4), Fr(8, 5), Fr(9, 10), Fr(6, 5)], 1),
    (9, "wall", "Rosa", "she", Fr(3), Fr(6, 5), "wall", None, None),
    (10, "book", "Sofia", "she", Fr(24), Fr(3, 8), None, [9, 64, 39, 33], 1),
    (11, "fence", "Dana", None, Fr(9, 4), Fr(3, 5), None, [Fr(3, 5), Fr(27, 20), Fr(9, 4), Fr(15, 4)], 3),
    (12, "wall", "Chen", "he", Fr(6), Fr(15, 4), "door", None, None),
]
FULL = {1, 2, 3}  # the first problem of each family: every step

OBJ = {"sign": ("sign", "signs", "placa", "placas"), "window": ("window", "windows", "janela", "janelas"),
       "wall": ("wall", "walls", "parede", "paredes"), "door": ("door", "doors", "porta", "portas")}
DEN = {2: ("half", "halves", "meio", "meios"), 3: ("third", "thirds", "terço", "terços"),
       4: ("fourth", "fourths", "quarto", "quartos"), 5: ("fifth", "fifths", "quinto", "quintos"),
       6: ("sixth", "sixths", "sexto", "sextos"), 7: ("seventh", "sevenths", "sétimo", "sétimos"),
       8: ("eighth", "eighths", "oitavo", "oitavos"), 9: ("ninth", "ninths", "nono", "nonos"),
       10: ("tenth", "tenths", "décimo", "décimos")}
WAYS = {1: ("The bar", "A barra"), 2: ("The reciprocal rule", "A regra do inverso"),
        3: ("Balance the equation", "Equilibrar a equação")}


def T(en: str, pt: str) -> dict:
    return {"en": en, "pt": pt}


def imp(f) -> str:
    """A number as the page computes it: 30, 2/5, 3/2."""
    f = Fr(f)
    return str(f.numerator) if f.denominator == 1 else f"{f.numerator}/{f.denominator}"


def mix(f) -> str:
    """A number as the worksheet writes it: 30, 2/5, 1 1/2."""
    f = Fr(f)
    if f.denominator == 1 or f < 1:
        return imp(f)
    w = f.numerator // f.denominator
    return f"{w} {imp(f - w)}"


class Ctx:
    """One problem's numbers and words."""

    def __init__(self, row):
        (self.n, self.fam, self.name, he, self.D, self.F, obj, opts, self.right) = row
        self.A, self.R = self.D / self.F, 1 / self.F
        self.opts = [Fr(o) for o in opts] if opts else None
        self.he_en = {"he": "He", "she": "She"}.get(he, "")
        self.he_pt = {"he": "ele", "she": "ela"}.get(he, "")
        if self.fam == "book":
            self.v, self.u_en, self.u_pt = "b", "pages", "páginas"
            self.whole_en, self.whole_pt = "the whole book", "o livro inteiro"
            self.text = T(f"{self.name} has read {imp(self.F)} of a book. {self.he_en} has read {imp(self.D)} pages so far. "
                          "How many pages are in the whole book?",
                          f"{self.name} leu {imp(self.F)} de um livro. Até agora, {self.he_pt} leu {imp(self.D)} páginas. "
                          "Quantas páginas tem o livro inteiro?")
            self.part_en, self.part_pt = f"the {imp(self.D)} pages {self.name} read", f"as {imp(self.D)} páginas que {self.name} leu"
        elif self.fam == "fence":
            self.v, self.u_en, self.u_pt = "g", "gallons", "galões"
            self.whole_en, self.whole_pt = "the whole fence", "a cerca inteira"
            g_pt = "galão" if self.D < 2 else "galões"
            self.text = T(f"{self.name} used {mix(self.D)} gallons of paint to paint {imp(self.F)} of a fence. "
                          "How many gallons will it take to paint the whole fence?",
                          f"{self.name} usou {mix(self.D)} {g_pt} de tinta para pintar {imp(self.F)} de uma cerca. "
                          "Quantos galões serão necessários para pintar a cerca inteira?")
            self.part_en = f"the {mix(self.D)} gallons {self.name} used"
            self.part_pt = f"os {mix(self.D)} galões que {self.name} usou"
        else:
            self.v, self.u_en, self.u_pt = "x", "liters", "litros"
            o1, on, p1, pn = OBJ[obj]
            self.o1, self.on, self.p1, self.pn = o1, on, p1, pn
            self.whole_en, self.whole_pt = f"1 {o1}", f"1 {p1}"
            self.text = T(f"{self.name} is painting some {on} that are all the same size. {self.he_en} used "
                          f"{imp(self.D)} liters of paint to cover {mix(self.F)} {on}. "
                          f"How many liters of paint are needed for 1 {o1}?",
                          f"{self.name} está pintando algumas {pn}, todas do mesmo tamanho. {self.he_pt.capitalize()} usou "
                          f"{imp(self.D)} litros de tinta para cobrir {mix(self.F)} {pn}. "
                          f"Quantos litros de tinta são necessários para 1 {p1}?")
            self.part_en = f"the {imp(self.D)} liters for all {mix(self.F)} {on}"
            self.part_pt = f"os {imp(self.D)} litros para todas as {mix(self.F)} {pn}"
        # the bar: book and fence cut the whole into F's bottom number and shade its top number; a wall's bar is
        # F's top number of pieces (9 fourths for 2 1/4 signs), of which F's bottom number make 1 object.
        f = self.F
        self.cut = f.denominator if self.fam != "wall" else f.numerator
        self.shade = f.numerator if self.fam != "wall" else f.numerator
        self.one = self.D / self.shade  # how much in one part
        self.dw = DEN.get(f.denominator, (f"1/{f.denominator}", f"1/{f.denominator}", f"1/{f.denominator}", f"1/{f.denominator}"))

    # -------- shared pieces
    def ans_sentence(self) -> dict:
        if self.fam == "book":
            return T(f"The whole book has {imp(self.A)} pages.", f"O livro inteiro tem {imp(self.A)} páginas.")
        if self.fam == "fence":
            return T(f"The whole fence takes {imp(self.A)} gallons of paint.", f"A cerca inteira precisa de {imp(self.A)} galões de tinta.")
        return T(f"1 {self.o1} needs {imp(self.A)} liters of paint.", f"1 {self.p1} precisa de {imp(self.A)} litros de tinta.")

    def unit(self) -> dict:
        return T(self.u_en, self.u_pt)

    def answer_hints(self) -> dict:
        """The predictable wrong answers to the whole question, each with its mistake."""
        h, D, F, A = {}, self.D, self.F, self.A

        def add(value, en, pt):
            k = imp(value)
            if Fr(value) != A and k not in h:
                h[k] = T(en, pt)

        bigger = F < 1
        if bigger:
            add(D * F, f"That is {imp(D)} × {imp(F)}: you multiplied. {imp(D)} is only part of the whole, so the whole must be MORE than {imp(D)}.",
                f"Isso é {imp(D)} × {imp(F)}: você multiplicou. {imp(D)} é só uma parte do todo, então o todo tem que ser MAIS que {imp(D)}.")
            add(D, f"That is what we already know: {self.part_en}. The question asks about {self.whole_en}.",
                f"Isso é o que já sabemos: {self.part_pt}. A pergunta é sobre {self.whole_pt}.")
            add(self.one, f"That is one part, 1/{F.denominator} of the whole. The whole has {F.denominator} parts.",
                f"Isso é uma parte, 1/{F.denominator} do todo. O todo tem {F.denominator} partes.")
            add(D * F.denominator, f"That is {imp(D)} × {F.denominator}. You still need to divide by {F.numerator}.",
                f"Isso é {imp(D)} × {F.denominator}. Você ainda precisa dividir por {F.numerator}.")
            add(self.one * (F.denominator - F.numerator), "That is the part that is left, not the whole.",
                "Isso é a parte que falta, não o todo.")
            if self.fam == "book":
                add(1, f"You are right that the whole book is {F.denominator}/{F.denominator}. But the question asks how many pages that is.",
                    f"Você está certo: o livro inteiro é {F.denominator}/{F.denominator}. Mas a pergunta pede quantas páginas isso dá.")
            add(F, f"{imp(F)} is the fraction of the {('book' if self.fam == 'book' else 'fence')}, not {self.u_en}.",
                f"{imp(F)} é a fração {'do livro' if self.fam == 'book' else 'da cerca'}, não {self.u_pt}.")
        else:
            add(D * F, f"That is {imp(D)} × {mix(F)}: you multiplied. {imp(D)} liters covered MORE than 1 {self.o1}, so 1 {self.o1} needs LESS than {imp(D)} liters.",
                f"Isso é {imp(D)} × {mix(F)}: você multiplicou. {imp(D)} litros cobriram MAIS que 1 {self.p1}, então 1 {self.p1} precisa de MENOS que {imp(D)} litros.")
            add(D, f"{imp(D)} liters covered all {mix(F)} {self.on}. 1 {self.o1} needs less.",
                f"{imp(D)} litros cobriram todas as {mix(F)} {self.pn}. 1 {self.p1} precisa de menos.")
            add(F, f"{mix(F)} is the number of {self.on}, not liters.", f"{mix(F)} é o número de {self.pn}, não litros.")
            add(1 / D * F, f"That is {mix(F)} ÷ {imp(D)}: {self.on} per liter. We want liters for 1 {self.o1}: {imp(D)} ÷ {mix(F)}.",
                f"Isso é {mix(F)} ÷ {imp(D)}: {self.pn} por litro. Queremos litros para 1 {self.p1}: {imp(D)} ÷ {mix(F)}.")
            add(self.one, f"That is one {self.dw[0]} of a {self.o1}. 1 {self.o1} is {F.denominator} {self.dw[1]}.",
                f"Isso é um {self.dw[2]} de {self.p1}. 1 {self.p1} são {F.denominator} {self.dw[3]}.")
            add(D * F.denominator, f"That is {imp(D)} × {F.denominator}. You still need to divide by {F.numerator}.",
                f"Isso é {imp(D)} × {F.denominator}. Você ainda precisa dividir por {F.numerator}.")
            add(D / F.numerator, f"That is one {self.dw[0]}. 1 {self.o1} is {F.denominator} {self.dw[1]}.",
                f"Isso é um {self.dw[2]}. 1 {self.p1} são {F.denominator} {self.dw[3]}.")
        return h

    def sheet_choice(self, qid: str) -> dict | None:
        """The worksheet's own multiple choice, last, as on paper."""
        if not self.opts:
            return None
        diag = self.answer_hints()
        hints = {}
        for k, o in enumerate(self.opts):
            if k == self.right:
                continue
            hints[str(k)] = diag.get(imp(o)) or T(
                f"Check it: {imp(self.F)} of {imp(o)} is not {mix(self.D)}.",
                f"Confira: {imp(self.F)} de {imp(o)} não dá {mix(self.D)}.")
        u = self.unit()
        return {"id": qid, "type": "choice",
                "text": T("Which choice on the worksheet matches your answer?", "Qual opção da folha combina com a sua resposta?"),
                "options": [T(f"{imp(o)} {u['en']}", f"{imp(o)} {u['pt']}") for o in self.opts],
                "answer": self.right, "hints": hints,
                "hint": T("Look for your answer in the four choices.", "Procure a sua resposta nas quatro opções."),
                "done": T(f"Yes. {chr(65 + self.right)}.", f"Isso. {chr(65 + self.right)}.")}


def num(qid, text, answer, hints, hint, done, unit=None, board=None, hint2=None, reveal=None) -> dict:
    q = {"id": qid, "type": "number", "text": text, "answer": imp(answer),
         "hints": {k: v for k, v in hints.items() if k != imp(answer)}, "hint": hint, "done": done}
    if unit:
        q["unit"] = unit
    if board:
        q["board"] = board
    if hint2:
        q["hint2"] = hint2
    if reveal:
        q["reveal"] = reveal
    return q


def choice(qid, text, options, hints, hint, done, board=None, answer=0, reveal=None) -> dict:
    q = {"id": qid, "type": "choice", "text": text, "options": options, "answer": answer, "hints": hints, "hint": hint, "done": done}
    if board:
        q["board"] = board
    if reveal:
        q["reveal"] = reveal
    return q


def H(pairs) -> dict:
    """Number hints, dropping a repeated key (the first wins)."""
    out = {}
    for value, t in pairs:
        k = imp(value)
        if k not in out:
            out[k] = t
    return out


def step(en, pt, questions, intro=None, tape=False) -> dict:
    s = {"title": T(en, pt), "questions": [q for q in questions if q]}
    if intro:
        s["intro"] = intro
    if tape:
        s["tape"] = True
    return s


# ---------------------------------------------------------------------------------------------------- the ways

def improper_q(c: Ctx, qid: str) -> dict | None:
    """A mixed number written as one fraction (2 1/4 -> 9/4), when the problem has one."""
    f = c.F if c.fam == "wall" else c.D
    if f.denominator == 1 or f < 1:
        return None
    w = f.numerator // f.denominator
    return num(qid, T(f"First write {mix(f)} as one fraction.", f"Primeiro escreva {mix(f)} como uma só fração."), f,
               H([(Fr(w * f.denominator, f.denominator), T(f"That is only the whole number, {w}. Add the {imp(f - w)} too.",
                                                         f"Isso é só a parte inteira, {w}. Some o {imp(f - w)} também.")),
                  (Fr(w + (f - w).numerator, f.denominator), T(f"Multiply the whole number by the bottom number first: {w} × {f.denominator}.",
                                                              f"Multiplique primeiro o número inteiro pelo de baixo: {w} × {f.denominator}."))]),
               T(f"{w} whole{'s' if w > 1 else ''} = {w * f.denominator}/{f.denominator}. Add {imp(f - w)}.",
                 f"{w} inteiro{'s' if w > 1 else ''} = {w * f.denominator}/{f.denominator}. Some {imp(f - w)}."),
               T(f"Yes. {mix(f)} = {imp(f)}.", f"Isso. {mix(f)} = {imp(f)}."))


def tape_labels(c: Ctx) -> dict:
    u = c.unit()
    if c.fam == "wall":
        return {"read": T(f"{imp(c.D)} liters", f"{imp(c.D)} litros"),
                "whole": T(f"1 {c.o1}: {imp(c.A)} liters", f"1 {c.p1}: {imp(c.A)} litros"),
                "whole_unknown": T(f"1 {c.o1}: ? liters", f"1 {c.p1}: ? litros"),
                "unit": c.F.denominator, "name": T(f"{mix(c.F)} {c.on}", f"{mix(c.F)} {c.pn}")}
    name = T("the whole book", "o livro inteiro") if c.fam == "book" else T("the whole fence", "a cerca inteira")
    return {"read": T(f"{mix(c.D)} {u['en']}", f"{mix(c.D)} {u['pt']}"),
            "whole": T(f"{name['en'].capitalize()}: {imp(c.A)} {u['en']}", f"{name['pt'].capitalize()}: {imp(c.A)} {u['pt']}"),
            "whole_unknown": T(f"{name['en'].capitalize()}: ? {u['en']}", f"{name['pt'].capitalize()}: ? {u['pt']}"),
            "name": name}


def way1(c: Ctx, full: bool) -> list:
    F, D, u = c.F, c.D, c.unit()
    steps = []
    if c.fam != "wall":
        thing_en, thing_pt = ("book", "livro") if c.fam == "book" else ("fence", "cerca")
        did_en = "read" if c.fam == "book" else "painted"
        did_pt = "leu" if c.fam == "book" else "pintou"
        if full:
            steps.append(step("Understand the problem", "Entender o problema", [
                choice("u_amount", T(f"How much paint did {c.name} use?", f"Quanta tinta {c.name} usou?"),
                       [T(f"{mix(D)} gallons", f"{mix(D)} galões"), T(f"{imp(F)} gallons", f"{imp(F)} galões"),
                        T("Enough for the whole fence", "O suficiente para a cerca inteira")],
                       {"1": T(f"{imp(F)} is how much of the fence got painted, not the paint.", f"{imp(F)} é quanto da cerca foi pintado, não a tinta."),
                        "2": T("Did the paint cover the whole fence? Read the first sentence again.", "A tinta cobriu a cerca inteira? Leia a primeira frase de novo.")},
                       T("Read the first sentence again.", "Leia a primeira frase de novo."),
                       T(f"Yes. {c.name} used {mix(D)} gallons.", f"Isso. {c.name} usou {mix(D)} galões.")),
                num("u_fraction", T("What fraction of the fence got painted?", "Que fração da cerca foi pintada?"), F,
                    H([(D, T(f"{mix(D)} is the paint. How much of the fence did it cover?", f"{mix(D)} é a tinta. Quanto da cerca ela cobriu?")),
                       (1, T("Not the whole fence. Read the first sentence again.", "Não a cerca inteira. Leia a primeira frase de novo."))]),
                    T("Find the fraction right after \"to paint\".", "Procure a fração logo depois de \"pintar\"."),
                    T(f"Yes. {imp(F)} of the fence.", f"Isso. {imp(F)} da cerca.")),
                choice("u_find", T("What do we need to find?", "O que precisamos encontrar?"),
                       [T("The gallons for the whole fence", "Os galões para a cerca inteira"),
                        T(f"The gallons for {imp(F)} of the fence", f"Os galões para {imp(F)} da cerca"),
                        T("How much of the fence is left", "Quanto da cerca falta")],
                       {"1": T(f"We already know that: {mix(D)} gallons.", f"Isso nós já sabemos: {mix(D)} galões."),
                        "2": T("Read the question at the end again.", "Leia a pergunta do fim de novo.")},
                       T("Read the question at the end.", "Leia a pergunta do fim."),
                       T("Yes. The gallons for the whole fence.", "Isso. Os galões para a cerca inteira.")),
            ]))
            steps.append(step("Estimate first", "Estimar primeiro", [
                choice("e_more", T(f"Will the whole fence need more or less than {mix(D)} gallons?", f"A cerca inteira vai precisar de mais ou menos que {mix(D)} galões?"),
                       [T(f"More than {mix(D)}", f"Mais que {mix(D)}"), T(f"Less than {mix(D)}", f"Menos que {mix(D)}")],
                       {"1": T(f"{mix(D)} gallons painted only part of the fence. Does the whole fence need more paint or less?",
                               f"{mix(D)} galões pintaram só uma parte da cerca. A cerca inteira precisa de mais tinta ou de menos?")},
                       T("Only part of the fence is painted.", "Só uma parte da cerca foi pintada."),
                       T(f"Yes. The whole fence needs more than {mix(D)} gallons.", f"Isso. A cerca inteira precisa de mais que {mix(D)} galões.")),
            ]))
        steps.append(step("Draw the bar", "Desenhar a barra", [
            {"id": "b_cut", "type": "cut",
             "text": T(f"The bar is {c.whole_en}. Into how many equal parts do we cut it for {imp(F)}?",
                       f"A barra é {c.whole_pt}. Em quantas partes iguais a cortamos para {imp(F)}?"),
             "answer": F.denominator,
             "hints": {str(F.numerator): T(f"{F.numerator} is how many parts {c.name} {did_en}. The bottom number tells how many equal parts make the whole.",
                                           f"{F.numerator} é quantas partes {c.name} {did_pt}. O número de baixo diz quantas partes iguais formam o todo.")},
             "hint": T(f"Look at the bottom number of {imp(F)}.", f"Olhe o número de baixo de {imp(F)}."),
             "done": T(f"Yes. {F.denominator} equal parts: each is 1/{F.denominator} of the {thing_en}.",
                       f"Isso. {F.denominator} partes iguais: cada uma é 1/{F.denominator} do {thing_pt}." if c.fam == "book" else
                       f"Isso. {F.denominator} partes iguais: cada uma é 1/{F.denominator} da {thing_pt}.")},
            {"id": "b_shade", "type": "shade", "reveal": "read",
             "text": T(f"Shade the part {c.name} {did_en}: {imp(F)}.", f"Pinte a parte que {c.name} {did_pt}: {imp(F)}."),
             "answer": F.numerator,
             "hints": {str(F.denominator): T(f"Did {c.name} {'read the whole book' if c.fam == 'book' else 'paint the whole fence'}?",
                                             f"{c.name} {'leu o livro inteiro' if c.fam == 'book' else 'pintou a cerca inteira'}?"),
                       "0": T("Click the parts to shade them.", "Clique nas partes para pintá-las.")},
             "hint": T(f"The top number of {imp(F)} tells how many parts.", f"O número de cima de {imp(F)} diz quantas partes."),
             "done": T(f"Yes. {F.numerator} parts hold {mix(D)} {u['en']}.", f"Isso. {F.numerator} partes têm {mix(D)} {u['pt']}.")},
        ], tape=True))
        tip = (T(f" Tip: write {mix(D)} as {imp(D)}.", f" Dica: escreva {mix(D)} como {imp(D)}.") if D.denominator > 1 and D > 1 else T("", ""))
        one_hints = H([(D, T(f"{mix(D)} is all {F.numerator} shaded parts. Share it among the {F.numerator} parts.",
                              f"{mix(D)} é o total das {F.numerator} partes pintadas. Reparta entre as {F.numerator} partes.")),
                       (D * F.numerator, T("Share means divide, not multiply.", "Repartir é dividir, não multiplicar.")),
                       (D / F.denominator, T(f"Only the {F.numerator} shaded parts hold the {mix(D)} {u['en']}, not all {F.denominator}.",
                                             f"Só as {F.numerator} partes pintadas têm os {mix(D)} {u['pt']}, não as {F.denominator}."))])
        qs = [num("b_one", T(f"{mix(D)} {u['en']} are shared by {F.numerator} equal parts. How much is in 1 part?{tip['en']}",
                             f"{mix(D)} {u['pt']} são repartidos em {F.numerator} partes iguais. Quanto há em 1 parte?{tip['pt']}"),
                  c.one, one_hints,
                  T(f"{imp(D)} ÷ {F.numerator} = ?", f"{imp(D)} ÷ {F.numerator} = ?"),
                  T(f"Yes. 1 part = {imp(c.one)} {u['en']}.", f"Isso. 1 parte = {imp(c.one)} {u['pt']}."),
                  unit=u, reveal=None if full else "fill")]
        if full:
            qs.append({"id": "b_fill", "type": "fill", "answer": imp(c.one),
                       "text": T("Write how much is in every part of the bar.", "Escreva quanto há em cada parte da barra."),
                       "hints": {"shaded_only": T("The parts that are not shaded are the same size. They hold the same amount.",
                                                  "As partes não pintadas têm o mesmo tamanho. Elas têm a mesma quantidade."),
                                 "zero": T("A part that is not shaded is not empty: it is just not done yet. All parts are equal.",
                                           "Uma parte não pintada não está vazia: só não foi feita ainda. Todas as partes são iguais."),
                                 "empty": T("Write a number in every part.", "Escreva um número em cada parte.")},
                       "hint": T("All the parts are equal.", "Todas as partes são iguais."),
                       "done": T(f"Yes. Every part is {imp(c.one)}.", f"Isso. Cada parte é {imp(c.one)}.")})
        qs.append(num("b_whole", T(f"The whole is {F.denominator} parts. How much is {c.whole_en}?",
                                   f"O todo são {F.denominator} partes. Quanto é {c.whole_pt}?"),
                      c.A, c.answer_hints(),
                      T(f"{F.denominator} parts × {imp(c.one)} = ?", f"{F.denominator} partes × {imp(c.one)} = ?"),
                      T(f"Yes. {F.denominator} × {imp(c.one)} = {imp(c.A)}.", f"Isso. {F.denominator} × {imp(c.one)} = {imp(c.A)}."),
                      unit=u, reveal="whole"))
        steps.append(step("One part, then the whole", "Uma parte, depois o todo", qs, tape=True))
        check = [num("c_check", T(f"Check: what is {imp(F)} of {imp(c.A)}? (÷ {F.denominator}, then × {F.numerator})",
                                  f"Confira: quanto é {imp(F)} de {imp(c.A)}? (÷ {F.denominator}, depois × {F.numerator})"),
                     D, H([(c.A / F.denominator, T(f"That is 1/{F.denominator}. Now multiply by {F.numerator}.", f"Isso é 1/{F.denominator}. Agora multiplique por {F.numerator}.")),
                           (c.A * F.numerator, T(f"Now divide by {F.denominator}.", f"Agora divida por {F.denominator}."))]),
                     T(f"{imp(c.A)} ÷ {F.denominator} = ?, then × {F.numerator}.", f"{imp(c.A)} ÷ {F.denominator} = ?, depois × {F.numerator}."),
                     T(f"Yes. {imp(F)} of {imp(c.A)} is {mix(D)}. It checks.", f"Isso. {imp(F)} de {imp(c.A)} é {mix(D)}. Confere."), unit=u)]
        sc = c.sheet_choice("c_sheet")
        if sc:
            check.append(sc)
        steps.append(step("Check your answer", "Conferir a resposta", check))
        return steps

    # ---- wall: the bar is the objects, cut into their pieces; 1 object is F's bottom number of pieces
    d, n0 = F.denominator, F.numerator
    w = n0 // d
    if full:
        steps.append(step("Understand the problem", "Entender o problema", [
            num("u_liters", T(f"How many liters of paint did {c.name} use?", f"Quantos litros de tinta {c.name} usou?"), D,
                H([(F, T(f"{mix(F)} is the number of {c.on}.", f"{mix(F)} é o número de {c.pn}."))]),
                T("Read the second sentence again.", "Leia a segunda frase de novo."),
                T(f"Yes. {imp(D)} liters.", f"Isso. {imp(D)} litros."), unit=c.unit()),
            choice("u_count", T(f"How many {c.on} did the paint cover?", f"Quantas {c.pn} a tinta cobriu?"),
                   [T(f"{mix(F)} {c.on}", f"{mix(F)} {c.pn}"), T(f"{imp(D)} {c.on}", f"{imp(D)} {c.pn}"), T(f"1 {c.o1}", f"1 {c.p1}")],
                   {"1": T(f"{imp(D)} is the liters of paint.", f"{imp(D)} são os litros de tinta."),
                    "2": T("The question asks about 1. How many did the paint already cover?", "A pergunta é sobre 1. Quantas a tinta já cobriu?")},
                   T("Read the second sentence again.", "Leia a segunda frase de novo."),
                   T(f"Yes. {mix(F)} {c.on}: more than {w}, less than {w + 1}.", f"Isso. {mix(F)} {c.pn}: mais que {w}, menos que {w + 1}.")),
            choice("u_find", T("What do we need to find?", "O que precisamos encontrar?"),
                   [T(f"The liters for 1 {c.o1}", f"Os litros para 1 {c.p1}"), T(f"The liters for all the {c.on}", f"Os litros para todas as {c.pn}"),
                    T(f"How many {c.on} there are", f"Quantas {c.pn} existem")],
                   {"1": T(f"We already know that: {imp(D)} liters.", f"Isso nós já sabemos: {imp(D)} litros."),
                    "2": T("Read the question at the end again.", "Leia a pergunta do fim de novo.")},
                   T("Read the question at the end.", "Leia a pergunta do fim."),
                   T(f"Yes. The liters for 1 {c.o1}.", f"Isso. Os litros para 1 {c.p1}.")),
        ]))
        steps.append(step("Estimate first", "Estimar primeiro", [
            choice("e_less", T(f"{imp(D)} liters covered more than 1 {c.o1}. Will 1 {c.o1} need more or less than {imp(D)} liters?",
                               f"{imp(D)} litros cobriram mais que 1 {c.p1}. 1 {c.p1} vai precisar de mais ou menos que {imp(D)} litros?"),
                   [T(f"Less than {imp(D)} liters", f"Menos que {imp(D)} litros"), T(f"More than {imp(D)} liters", f"Mais que {imp(D)} litros")],
                   {"1": T(f"{imp(D)} liters were enough for {mix(F)} {c.on}. Does 1 {c.o1} need all of it, or more?",
                           f"{imp(D)} litros foram suficientes para {mix(F)} {c.pn}. 1 {c.p1} precisa de tudo isso, ou mais?")},
                   T(f"1 {c.o1} is less than {mix(F)} {c.on}.", f"1 {c.p1} é menos que {mix(F)} {c.pn}."),
                   T(f"Yes. Less than {imp(D)} liters. This time the answer is smaller!", f"Isso. Menos que {imp(D)} litros. Desta vez a resposta é menor!")),
        ]))
    steps.append(step("Draw the bar", "Desenhar a barra", [
        {"id": "b_cut", "type": "cut",
         "text": T(f"Cut each {c.o1} into {c.dw[1]}. How many {c.dw[1]} are in {mix(F)} {c.on}? Cut the bar into that many pieces.",
                   f"Corte cada {c.p1} em {c.dw[3]}. Quantos {c.dw[3]} há em {mix(F)} {c.pn}? Corte a barra nesse número de partes."),
         "answer": n0,
         "hints": {str(d): T(f"{d} {c.dw[1]} make only 1 {c.o1}. The paint covered {mix(F)} {c.on}.",
                             f"{d} {c.dw[3]} formam só 1 {c.p1}. A tinta cobriu {mix(F)} {c.pn}."),
                   str(w): T(f"Count {c.dw[1]}, not whole {c.on}. Each whole {c.o1} has {d} {c.dw[1]}.",
                             f"Conte {c.dw[3]}, não {c.pn} inteiras. Cada {c.p1} inteira tem {d} {c.dw[3]}.")},
         "hint": T(f"{w} whole {c.on if w > 1 else c.o1} = {w * d} {c.dw[1]}, plus {n0 - w * d} more.",
                   f"{w} {c.pn if w > 1 else c.p1} inteira{'s' if w > 1 else ''} = {w * d} {c.dw[3]}, mais {n0 - w * d}."),
         "done": T(f"Yes. {mix(F)} = {imp(F)}: {n0} {c.dw[1]}. Every {d} of them make 1 {c.o1}.",
                   f"Isso. {mix(F)} = {imp(F)}: {n0} {c.dw[3]}. Cada {d} deles formam 1 {c.p1}.")},
        choice("b_cover", T(f"Did the {imp(D)} liters cover all {n0} pieces?", f"Os {imp(D)} litros cobriram todas as {n0} partes?"),
               [T("Yes, all of them", "Sim, todas"), T(f"No, only {d}", f"Não, só {d}")],
               {"1": T(f"The paint covered all {mix(F)} {c.on}, so all {n0} pieces.", f"A tinta cobriu todas as {mix(F)} {c.pn}, então todas as {n0} partes.")},
               T("Read the second sentence again.", "Leia a segunda frase de novo."),
               T(f"Yes. {imp(D)} liters are shared by all {n0} pieces.", f"Isso. {imp(D)} litros são repartidos entre as {n0} partes."), reveal="shade_all"),
    ], tape=True))
    qs = [num("b_one", T(f"{imp(D)} liters are shared by {n0} equal pieces. How many liters for 1 piece?",
                         f"{imp(D)} litros são repartidos em {n0} partes iguais. Quantos litros para 1 parte?"),
              c.one, H([(Fr(n0) / D, T(f"That is {n0} ÷ {imp(D)}. Share the {imp(D)} liters among {n0} pieces: {imp(D)} ÷ {n0}.",
                                       f"Isso é {n0} ÷ {imp(D)}. Reparta os {imp(D)} litros entre {n0} partes: {imp(D)} ÷ {n0}.")),
                        (D * n0, T("Share means divide, not multiply.", "Repartir é dividir, não multiplicar.")),
                        (D / d, T(f"Share among all {n0} pieces, not {d}.", f"Reparta entre as {n0} partes, não {d}."))]),
              T(f"{imp(D)} ÷ {n0} = {imp(D)}/{n0}. Simplify it.", f"{imp(D)} ÷ {n0} = {imp(D)}/{n0}. Simplifique."),
              T(f"Yes. 1 piece = {imp(c.one)} liter.", f"Isso. 1 parte = {imp(c.one)} litro."),
              unit=c.unit(), reveal=None if (full and n0 <= 10) else "fill")]
    if full and n0 <= 10:
        qs.append({"id": "b_fill", "type": "fill", "answer": imp(c.one),
                   "text": T("Write the liters in every piece of the bar.", "Escreva os litros em cada parte da barra."),
                   "hints": {"shaded_only": T("Every piece got the same paint.", "Cada parte recebeu a mesma tinta."),
                             "zero": T("Every piece got paint.", "Todas as partes receberam tinta."),
                             "empty": T("Write a number in every piece.", "Escreva um número em cada parte.")},
                   "hint": T("All the pieces are equal.", "Todas as partes são iguais."),
                   "done": T(f"Yes. Every piece is {imp(c.one)} liter.", f"Isso. Cada parte é {imp(c.one)} litro.")})
    qs.append(num("b_whole", T(f"1 {c.o1} is {d} {c.dw[1]}. How many liters for 1 {c.o1}?", f"1 {c.p1} são {d} {c.dw[3]}. Quantos litros para 1 {c.p1}?"),
                  c.A, c.answer_hints(), T(f"{d} × {imp(c.one)} = ?", f"{d} × {imp(c.one)} = ?"),
                  T(f"Yes. {d} × {imp(c.one)} = {imp(c.A)} liters.", f"Isso. {d} × {imp(c.one)} = {imp(c.A)} litros."),
                  unit=c.unit(), reveal="whole"))
    steps.append(step(f"One piece, then 1 {c.o1}", f"Uma parte, depois 1 {c.p1}", qs, tape=True))
    check = [num("c_check", T(f"Check: {mix(F)} {c.on} at {imp(c.A)} liters each. What is {imp(F)} × {imp(c.A)}?",
                              f"Confira: {mix(F)} {c.pn} com {imp(c.A)} litros cada. Quanto é {imp(F)} × {imp(c.A)}?"),
                 D, H([(c.A, T(f"That is 1 {c.o1}. Multiply by {imp(F)}.", f"Isso é 1 {c.p1}. Multiplique por {imp(F)}."))]),
                 T("Top times top, bottom times bottom, then simplify.", "Cima vezes cima, baixo vezes baixo, depois simplifique."),
                 T(f"Yes. {imp(D)} liters. It checks.", f"Isso. {imp(D)} litros. Confere."), unit=c.unit())]
    if full:
        check.append(choice("c_equation", T("The worksheet asks for an equation. Which one matches the question?", "A folha pede uma equação. Qual combina com a pergunta?"),
                            [T(f"{imp(D)} ÷ {mix(F)} = ?", f"{imp(D)} ÷ {mix(F)} = ?"), T(f"{mix(F)} ÷ {imp(D)} = ?", f"{mix(F)} ÷ {imp(D)} = ?"),
                             T(f"{imp(D)} × {mix(F)} = ?", f"{imp(D)} × {mix(F)} = ?")],
                            {"1": T(f"That shares {c.on} among liters. We share the liters among the {c.on}.", f"Isso reparte {c.pn} entre litros. Repartimos os litros entre as {c.pn}."),
                             "2": T("Multiplying would make it bigger. 1 needs less.", "Multiplicar deixaria maior. 1 precisa de menos.")},
                            T(f"Liters shared among {c.on}.", f"Litros repartidos entre {c.pn}."),
                            T(f"Yes. {imp(D)} ÷ {mix(F)} = {imp(c.A)}.", f"Isso. {imp(D)} ÷ {mix(F)} = {imp(c.A)}.")))
    steps.append(step("Check your answer", "Conferir a resposta", check))
    return steps


def multiply_qs(c: Ctx, prefix: str, full: bool, left) -> list:
    """D × R worked out: top times top, bottom times bottom, then simplest form."""
    D, R, v, u = c.D, c.R, c.v, c.unit()
    top, bot = D.numerator * R.numerator, D.denominator * R.denominator
    ans_h = c.answer_hints()
    if not full:
        return [num(f"{prefix}_ans", T(f"What is {left}? That is the answer.", f"Quanto é {left}? Essa é a resposta."), c.A, ans_h,
                    T(f"Top times top: {D.numerator} × {R.numerator}. Bottom times bottom: {D.denominator} × {R.denominator}. Then simplify.",
                      f"Cima vezes cima: {D.numerator} × {R.numerator}. Baixo vezes baixo: {D.denominator} × {R.denominator}. Depois simplifique."),
                    T(f"Yes. {v} = {imp(c.A)} {u['en']}.", f"Isso. {v} = {imp(c.A)} {u['pt']}."), unit=u, board=f"{v} = {imp(c.A)}")]
    return [
        num(f"{prefix}_top", T(f"Top times top: what is {D.numerator} × {R.numerator}?", f"Cima vezes cima: quanto é {D.numerator} × {R.numerator}?"), top,
            H([(D.numerator + R.numerator, T("That is plus. Multiply.", "Isso é mais. Multiplique."))]),
            T(f"Count by {D.numerator}s, {R.numerator} times.", f"Conte de {D.numerator} em {D.numerator}, {R.numerator} vezes."),
            T(f"Yes. {top} on top.", f"Isso. {top} em cima.")),
        num(f"{prefix}_bot", T(f"Bottom times bottom: what is {D.denominator} × {R.denominator}?", f"Baixo vezes baixo: quanto é {D.denominator} × {R.denominator}?"), bot,
            H([(D.denominator + R.denominator, T("That is plus. Multiply.", "Isso é mais. Multiplique."))]),
            T(f"A whole number has 1 on the bottom. Multiply the two bottom numbers.", f"Um número inteiro tem 1 embaixo. Multiplique os dois números de baixo."),
            T(f"Yes. {bot} on the bottom.", f"Isso. {bot} embaixo."), board=f"{v} = {top}/{bot}"),
        num(f"{prefix}_ans", T(f"Simplify {top}/{bot}. That is the answer.", f"Simplifique {top}/{bot}. Essa é a resposta."), c.A,
            ans_h, T(f"Divide the top and the bottom by the same number. What divides {top} and {bot}?",
                     f"Divida o de cima e o de baixo pelo mesmo número. Que número divide {top} e {bot}?"),
            T(f"Yes. {v} = {imp(c.A)} {u['en']}.", f"Isso. {v} = {imp(c.A)} {u['pt']}."), unit=u, board=f"{v} = {imp(c.A)}"),
    ]


def recip_q(c: Ctx, qid: str, text: dict, board=None) -> dict:
    F, R = c.F, c.R
    pairs = [(F, T("That is the same fraction. Flip it: the top goes to the bottom.", "Essa é a mesma fração. Inverta: o de cima vai para baixo.")),
             (Fr(F.denominator), T(f"Close! Don't lose the {F.numerator}. It goes to the bottom.", f"Quase! Não perca o {F.numerator}. Ele vai para baixo."))]
    if F < 1:
        pairs.append((1 - F, T("Flipping is not taking away from 1. Swap the top and bottom numbers.", "Inverter não é tirar de 1. Troque o número de cima com o de baixo.")))
    return num(qid, text, R, H(pairs), T(f"Swap the top and bottom numbers of {imp(F)}.", f"Troque o número de cima com o de baixo de {imp(F)}."),
               T(f"Yes. {imp(F)} × {imp(R)} = 1.", f"Isso. {imp(F)} × {imp(R)} = 1."), board=board)


def check_q(c: Ctx, qid: str) -> dict:
    F, A, D = c.F, c.A, c.D
    return num(qid, T(f"Check: what is {imp(F)} × {imp(A)}? It should be {mix(D)}.", f"Confira: quanto é {imp(F)} × {imp(A)}? Deve dar {mix(D)}."),
               D, H([(A, T(f"Multiply by {imp(F)}.", f"Multiplique por {imp(F)}."))]),
               T("Top times top, bottom times bottom, then simplify.", "Cima vezes cima, baixo vezes baixo, depois simplifique."),
               T(f"Yes. {imp(F)} × {imp(A)} = {mix(D)}. It checks.", f"Isso. {imp(F)} × {imp(A)} = {mix(D)}. Confere."),
               unit=c.unit(), board=f"{imp(F)} × {imp(A)} = {imp(D)} ✓")


def division_q(c: Ctx, qid: str, board: str) -> dict:
    D, F = c.D, c.F
    if c.fam == "wall":
        h1 = T(f"That shares {c.on} among liters. We share the {imp(D)} liters among {mix(F)} {c.on}.",
               f"Isso reparte {c.pn} entre litros. Repartimos os {imp(D)} litros entre {mix(F)} {c.pn}.")
        h2 = T("Multiplying makes it bigger. 1 needs less.", "Multiplicar deixa maior. 1 precisa de menos.")
    else:
        h1 = T(f"Start with what we know: {mix(D)} {c.u_en} are {imp(F)} of the whole.", f"Comece pelo que sabemos: {mix(D)} {c.u_pt} são {imp(F)} do todo.")
        h2 = T(f"That finds {imp(F)} of {mix(D)}. But {mix(D)} is the part, not the whole.", f"Isso calcula {imp(F)} de {mix(D)}. Mas {mix(D)} é a parte, não o todo.")
    d, f = mix(D), mix(F)
    return choice(qid, T("Which division answers the question?", "Qual divisão responde à pergunta?"),
                  [T(f"{d} ÷ {f}", f"{d} ÷ {f}"), T(f"{f} ÷ {d}", f"{f} ÷ {d}"), T(f"{d} × {f}", f"{d} × {f}")],
                  {"1": h1, "2": h2},
                  # the rule, never the division itself (an audit found the hint wrote the right choice out)
                  T(f"The answer = what we know ÷ the {'number of ' + c.on if c.fam == 'wall' else 'fraction'}. Which number do we know? It goes first.",
                    f"A resposta = o que sabemos ÷ {'o número de ' + c.pn if c.fam == 'wall' else 'a fração'}. Que número nós sabemos? Ele vem primeiro."),
                  T(f"Yes. {c.v} = {d} ÷ {f}.", f"Isso. {c.v} = {d} ÷ {f}."), board=board)


def v_of(c: Ctx) -> str:
    return c.v


def letter_q(c: Ctx, qid: str) -> dict:
    mean = {"book": T("the pages in the whole book", "as páginas do livro inteiro"),
            "fence": T("the gallons for the whole fence", "os galões para a cerca inteira")}.get(c.fam) or \
        T(f"the liters for 1 {c.o1}", f"os litros para 1 {c.p1}")
    return choice(qid, T(f"The letter {c.v} stands for the number we want. What is it?", f"A letra {c.v} representa o número que queremos. O que é?"),
                  [mean, T(f"{mix(c.D)} {c.u_en}", f"{mix(c.D)} {c.u_pt}"), T(f"{mix(c.F)}", f"{mix(c.F)}")],
                  {"1": T(f"We already know {mix(c.D)}.", f"Nós já sabemos {mix(c.D)}."), "2": T(f"We already know {mix(c.F)}.", f"Nós já sabemos {mix(c.F)}.")},
                  T("Read the question at the end.", "Leia a pergunta do fim."),
                  T(f"Yes. {c.v} is {mean['en']}.", f"Isso. {c.v} é {mean['pt']}."))


def estimate_q(c: Ctx, qid: str, what: str) -> dict:
    bigger = c.F < 1
    opts = [T(f"Bigger than {mix(c.D)}", f"Maior que {mix(c.D)}"), T(f"Smaller than {mix(c.D)}", f"Menor que {mix(c.D)}")]
    right = 0 if bigger else 1
    hint = T(f"Is {mix(c.F)} less than 1 or more than 1? Dividing by less than 1 makes it bigger; by more than 1, smaller.",
             f"{mix(c.F)} é menos que 1 ou mais que 1? Dividir por menos que 1 deixa maior; por mais que 1, menor.")
    return choice(qid, T(f"Will {what} be bigger or smaller than {mix(c.D)}?", f"{what} vai dar maior ou menor que {mix(c.D)}?"),
                  opts, {str(1 - right): hint}, hint,
                  T("Yes. " + ("Dividing by a fraction less than 1 gives a bigger answer." if bigger else "Dividing by a number more than 1 gives a smaller answer."),
                    "Isso. " + ("Dividir por uma fração menor que 1 dá uma resposta maior." if bigger else "Dividir por um número maior que 1 dá uma resposta menor.")),
                  answer=right)


def same_q(c: Ctx, qid: str, what_en: str, what_pt: str) -> dict:
    return choice(qid, T(f"Is it the same answer you found {what_en}?", f"É a mesma resposta que você encontrou {what_pt}?"),
                  [T("Yes", "Sim"), T("No", "Não")], {"1": T(f"Look at your answer: {imp(c.A)}. What did the bar give?", f"Olhe a sua resposta: {imp(c.A)}. O que a barra deu?")},
                  T("Compare the two answers.", "Compare as duas respostas."),
                  T("Yes! Different ways, the same answer.", "Isso! Jeitos diferentes, a mesma resposta."))


def way2(c: Ctx, full: bool) -> list:
    v, D, F, R = c.v, c.D, c.F, c.R
    steps = [step("Write the division", "Escrever a divisão",
                  ([letter_q(c, "w_letter")] if full else []) + [division_q(c, "w_div", f"{v} = {mix(D)} ÷ {mix(F)}")]
                  + ([estimate_q(c, "w_est", f"{mix(D)} ÷ {mix(F)}")] if full else []),
                  intro=T("Same problem, a new way: dividing by a fraction is the same as multiplying by its reciprocal.",
                          "O mesmo problema, um jeito novo: dividir por uma fração é o mesmo que multiplicar pelo seu inverso.") if full else None)]
    qs = []
    imp_q = improper_q(c, "w_imp")
    if imp_q:
        qs.append(imp_q)
    qs.append(recip_q(c, "w_recip", T(f"What is the reciprocal of {imp(F)}?", f"Qual é o inverso de {imp(F)}?")))
    qs.append(choice("w_rewrite", T(f"Keep {imp(D)}, change ÷ to ×, flip {imp(F)}. Which one is it?", f"Mantenha {imp(D)}, troque ÷ por ×, inverta {imp(F)}. Qual é?"),
                     [T(f"{imp(D)} × {imp(R)}", f"{imp(D)} × {imp(R)}"), T(f"{imp(D)} × {imp(F)}", f"{imp(D)} × {imp(F)}"),
                      T(f"{imp(1 / D)} × {imp(F)}", f"{imp(1 / D)} × {imp(F)}")],
                     {"1": T(f"You changed ÷ to ×, but you did not flip {imp(F)}.", f"Você trocou ÷ por ×, mas não inverteu {imp(F)}."),
                      "2": T("Keep the first number. Flip only the divisor.", "Mantenha o primeiro número. Inverta só o divisor.")},
                     T("Keep, change, flip.", "Mantenha, troque, inverta."),
                     T(f"Yes. {imp(D)} ÷ {imp(F)} = {imp(D)} × {imp(R)}.", f"Isso. {imp(D)} ÷ {imp(F)} = {imp(D)} × {imp(R)}."),
                     board=f"{v} = {imp(D)} × {imp(R)}"))
    steps.append(step("Flip and multiply", "Inverter e multiplicar", qs))
    steps.append(step("Multiply", "Multiplicar", multiply_qs(c, "w_mul", full, f"{imp(D)} × {imp(R)}")))
    last = [check_q(c, "w_check")]
    if full:
        last.append(same_q(c, "w_same", "with the bar", "com a barra"))
    steps.append(step("Check your answer", "Conferir a resposta", last))
    return steps


def way3(c: Ctx, full: bool) -> list:
    v, D, F, R = c.v, c.D, c.F, c.R
    eq = f"{mix(F)} × {v} = {mix(D)}"
    if c.fam == "wall":
        why = T(f"{mix(F)} {c.on} × liters for 1 {c.o1} = {imp(D)} liters.", f"{mix(F)} {c.pn} × litros para 1 {c.p1} = {imp(D)} litros.")
    else:
        why = T(f"{imp(F)} of the whole is {mix(D)}.", f"{imp(F)} do todo é {mix(D)}.")
    eq_q = choice("q_eq", T(f"Which equation says it? ({why['en']})", f"Qual equação diz isso? ({why['pt']})"),
                  [T(eq, eq), T(f"{mix(F)} × {mix(D)} = {v}", f"{mix(F)} × {mix(D)} = {v}"), T(f"{v} − {mix(F)} = {mix(D)}", f"{v} − {mix(F)} = {mix(D)}")],
                  {"1": T(f"That multiplies the {mix(D)} we know. {v} is the unknown: {mix(F)} × {v}.", f"Isso multiplica o {mix(D)} que sabemos. {v} é o desconhecido: {mix(F)} × {v}."),
                   "2": T("\"Of\" and \"each\" mean times, not minus.", "\"De\" e \"cada\" querem dizer vezes, não menos.")},
                  T(f"{mix(F)} times the unknown {v} is {mix(D)}.", f"{mix(F)} vezes o desconhecido {v} é {mix(D)}."),
                  T(f"Yes. {eq}.", f"Isso. {eq}."), board=eq)
    steps = [step("Write the equation", "Escrever a equação", [eq_q],
                  intro=T("Same problem, a third way: keep the equation balanced. Whatever you do to one side, do to the other.",
                          "O mesmo problema, um terceiro jeito: mantenha a equação equilibrada. O que você faz de um lado, faça do outro.") if full else None)]
    alone = [q for q in [improper_q(c, "q_imp")] if q]
    alone.append(recip_q(c, "q_recip", T(f"What number times {imp(F)} gives 1?", f"Que número vezes {imp(F)} dá 1?")))
    if full:
        alone.append(choice("q_both", T(f"Multiply by {imp(R)} and keep the balance. Which one is right?", f"Multiplique por {imp(R)} e mantenha o equilíbrio. Qual está certo?"),
                            [T(f"{imp(R)} × {imp(F)} × {v} = {imp(R)} × {imp(D)}", f"{imp(R)} × {imp(F)} × {v} = {imp(R)} × {imp(D)}"),
                             T(f"{imp(R)} × {imp(F)} × {v} = {imp(D)}", f"{imp(R)} × {imp(F)} × {v} = {imp(D)}"),
                             T(f"{imp(F)} × {v} = {imp(R)} × {imp(D)}", f"{imp(F)} × {v} = {imp(R)} × {imp(D)}")],
                            {"1": T("You multiplied only the left side. The scale tips.", "Você multiplicou só o lado esquerdo. A balança pende."),
                             "2": T("You multiplied only the right side. The scale tips.", "Você multiplicou só o lado direito. A balança pende.")},
                            T("Multiply both sides by the same number.", "Multiplique os dois lados pelo mesmo número."),
                            T("Yes. Both sides, so it stays balanced.", "Isso. Os dois lados, então continua equilibrado."),
                            board=f"{imp(R)} × {imp(F)} × {v} = {imp(R)} × {imp(D)}"))
        alone.append(num("q_one", T(f"What is {imp(R)} × {imp(F)}?", f"Quanto é {imp(R)} × {imp(F)}?"), 1,
                         H([(Fr(F.numerator * F.denominator), T("That is only the top. What is the bottom?", "Isso é só o de cima. E o de baixo?"))]),
                         T("Top times top, bottom times bottom.", "Cima vezes cima, baixo vezes baixo."),
                         T(f"Yes. 1, so {v} is alone: {v} = {imp(R)} × {imp(D)}.", f"Isso. 1, então {v} fica sozinho: {v} = {imp(R)} × {imp(D)}."),
                         board=f"{v} = {imp(R)} × {imp(D)}"))
    else:
        alone.append(choice("q_both", T(f"Multiply both sides by {imp(R)}. What is left?", f"Multiplique os dois lados por {imp(R)}. O que sobra?"),
                            [T(f"{v} = {imp(R)} × {imp(D)}", f"{v} = {imp(R)} × {imp(D)}"), T(f"{v} = {imp(F)} × {imp(D)}", f"{v} = {imp(F)} × {imp(D)}"),
                             T(f"{v} = {imp(D)}", f"{v} = {imp(D)}")],
                            {"1": T(f"Both sides get {imp(R)}, not {imp(F)}.", f"Os dois lados recebem {imp(R)}, não {imp(F)}."),
                             "2": T(f"The right side was multiplied by {imp(R)} too.", f"O lado direito também foi multiplicado por {imp(R)}.")},
                            T(f"{imp(R)} × {imp(F)} = 1 on the left; the right gets × {imp(R)}.", f"{imp(R)} × {imp(F)} = 1 à esquerda; a direita recebe × {imp(R)}."),
                            T(f"Yes. {v} = {imp(R)} × {imp(D)}.", f"Isso. {v} = {imp(R)} × {imp(D)}."), board=f"{v} = {imp(R)} × {imp(D)}"))
    steps.append(step(f"Get {v} alone", f"Deixar {v} sozinho", alone))
    steps.append(step("Multiply", "Multiplicar", multiply_qs(c, "q_mul", full, f"{imp(R)} × {imp(D)}")))
    last = [check_q(c, "q_check")]
    if full:
        last.append(same_q(c, "q_same", "with the bar and the rule", "com a barra e com a regra"))
    steps.append(step("Check your answer", "Conferir a resposta", last))
    return steps


# ---------------------------------------------------------------------------------------------------- the set

def _hand_lesson(way: int, c: Ctx) -> dict:
    """Problem 1's hand-written file for one way, without its "try one on your own" step."""
    name = HAND if way == 1 else f"{HAND}_way{way}"
    p = msp.load(name)
    steps = [s for s in p["steps"] if not s.get("transfer")]
    lesson = {"steps": steps}
    if p.get("tape"):
        t = copy.deepcopy(p["tape"])
        t["name"] = T("the whole book", "o livro inteiro")
        lesson["tape"] = t
    return lesson


def lessons() -> list:
    out = []
    for row in TABLE:
        c = Ctx(row)
        full = c.n in FULL
        for way in (1, 2, 3):
            if c.n == 1:
                lesson = _hand_lesson(way, c)
            else:
                lesson = {"steps": {1: way1, 2: way2, 3: way3}[way](c, full)}
                if way == 1:
                    lesson["tape"] = tape_labels(c)
            lesson.update({"id": f"p{c.n:02d}w{way}", "problem": c.n, "way": way, "family": c.fam,
                           "way_title": T(*WAYS[way]), "text": c.text, "finish": c.ans_sentence(), "answer": imp(c.A)})
            out.append(lesson)
    return out


def build_set() -> dict:
    return {
        "schema": msp.SET_SCHEMA, "unit_id": UNIT_ID, "id": SET_ID,
        "title": T("Fraction Quest: Find the Whole", "Missão Fração: Encontre o todo"),
        # The title screen (user request 2026-12-16: "more gaming style")
        "game": {"name": T("FRACTION QUEST", "MISSÃO FRAÇÃO"),
                 "tagline": T("Find the whole! 12 problems × 3 ways = 36 stages",
                              "Encontre o todo! 12 problemas × 3 jeitos = 36 fases")},
        "eyebrow": "Grade 6 Math · Unit 4 · Lesson 11 · Step by step",
        "source": "Dividing Fractions Practice: Finding the Whole (Gochiz, 2026-12-17)",
        "not_whole": T("The question asks for a number of pages, not a fraction of the book. Your answer is a whole number of pages.",
                       "A pergunta pede um número de páginas, não uma fração do livro. A sua resposta é um número inteiro de páginas."),
        "persist": T("Keep thinking. Read the hint and try again.", "Continue pensando. Leia a dica e tente de novo."),
        "persist_more": T("Slow down. Read the problem again from the start, then read the hint one more time. You can figure this out.",
                          "Vá com calma. Leia o problema de novo desde o começo e depois leia a dica mais uma vez. Você consegue descobrir."),
        "lessons": lessons(),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dump", type=Path, help="write the whole set as readable JSON")
    args = ap.parse_args(argv)
    s = msp.check_set(build_set())
    if args.dump:
        args.dump.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"lessons": len(s["lessons"]), "questions": sum(len(q) for q in [[q for st in l["steps"] for q in st["questions"]] for l in s["lessons"]])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
