"""The words that tell no episode from another, without accents, in the languages a library is the likeliest to be in.

« Part One » and « The Storm » are built alike, and any series can have the first: only a list tells them apart.
A language that is missing costs little: numbered in the same words, its titles are told by their season.
"""
from typing import Final

_BY_NUMBER: Final[tuple[str, ...]] = (
    "one first un une premier premiere ein eins erste erster uno una primero primera primo prima um uma primeiro primeira",
    "two second deux deuxieme seconde zwei zweite zweiter dos segundo segunda due secondo dois duas",
    "three third trois troisieme drei dritte dritter tres tercero tercera tre terzo terza terceiro terceira",
    "four fourth quatre quatrieme vier vierte vierter cuatro cuarto cuarta quattro quarto quarta quatro",
    "five fifth cinq cinquieme funf funfte funfter cinco quinto quinta cinque",
    "six sixth sixieme sechs sechste sechster seis sexto sexta sei sesto sesta",
    "seven seventh sept septieme sieben siebte siebter siete septimo septima sette settimo settima sete setimo setima",
    "eight eighth huit huitieme acht achte achter ocho octavo octava otto ottavo ottava oito oitavo oitava",
    "nine ninth neuf neuvieme neun neunte neunter nueve noveno novena nove nono nona",
    "ten tenth dix dixieme zehn zehnte zehnter diez decimo decima dieci dez",
    "eleven eleventh onze onzieme elf elfte elfter once undici",
    "twelve twelfth douze douzieme zwolf zwolfte zwolfter doce dodici doze",
)
_ROMAN: Final[str] = "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv"

NUMBER_WORDS: Final[dict[str, int]] = {
    word: number for number, words in enumerate(_BY_NUMBER, 1) for word in words.split()
} | {word: number for number, word in enumerate(_ROMAN.split(), 1)}

# One source writes them and another does not: « The Storm », « Storm ».
SMALL_WORDS: Final[frozenset[str]] = frozenset(
    "the a an and of le la les l et de du des d der die das und eine el los las y il lo gli e o os as".split()
)
