// Règle ESLint : des données écrites dans le code, en liste, en objet, en texte ou à l'écran.
import { seuil } from './seuils.mjs'

const VALEURS = seuil('valeurs')
const CELLULES = seuil('cellules')
const REMEDE =
  'ce sont des données. Fais-en une table et un écran pour les saisir, où les vraies valeurs entrent une fois l’app en ligne ; ne découpe rien pour passer sous la limite'
const NOM_DE_CODE = /^[a-z][\w-]*$/ // champ, type, statut
const NOMBRE_SEPARE = /\d\s*[;,|}\]\t\n]/g // dans un texte : un CSV ou un JSON collé
const MONTANT = /(^|:)[\d\s.,-]*\d\s*$|\d\s*([kM]?€(\s*(HT|TTC))?|%)\s*$/ // « 1200 », « Achats : 1 200 », « 40 % »
const somme = (noeuds, compter) => noeuds.reduce((total, noeud) => total + compter(noeud), 0)

const texte = (contenu) => (NOM_DE_CODE.test(contenu) ? 0 : Math.max(1, contenu.match(NOMBRE_SEPARE)?.length ?? 0))

/** Un montant écrit en dur, mis en forme ou non : 1200, -3, '1 200 €', euros(1200). */
function montant({ type, value, argument, expression, arguments: args }) {
  if (type === 'CallExpression') return args.length > 0 && args.every(montant)
  const dedans = argument ?? expression
  return dedans ? montant(dedans) : MONTANT.test(value)
}

export const donnees = {
  meta: { type: 'problem', schema: [] },
  create(context) {
    const comptes = new Set() // ce que contient une liste ou une cellule compte avec elle
    let cellules = 0
    const compter = (node) => {
      if (++cellules === CELLULES + 1)
        context.report({
          node,
          message: `Plus de ${CELLULES} cellules ou montants remplis à la main : ${REMEDE}. (Un intitulé va dans <th> ou <dt>, un texte d’aide dans <p> ; les mois, les statuts, dans une courte liste et .map().)`,
        })
    }

    /** Nombres et textes écrits en dur. Ce que rend une fonction n'en est pas : z.string().max(120, '…'). */
    function valeurs(noeud) {
      comptes.add(noeud)
      switch (noeud?.type) {
        case 'Literal':
          return typeof noeud.value === 'string' ? texte(noeud.value) : Number(typeof noeud.value === 'number')
        case 'TemplateLiteral':
          return noeud.expressions.length ? 0 : texte(noeud.quasis[0].value.cooked)
        case 'BinaryExpression': // 1200 * 100
          return Math.min(valeurs(noeud.left), valeurs(noeud.right))
        case 'UnaryExpression':
        case 'SpreadElement':
          return valeurs(noeud.argument)
        case 'TSAsExpression':
        case 'TSSatisfiesExpression':
          return valeurs(noeud.expression)
        case 'Property': // { Achats: 1200 } : deux valeurs
          return (noeud.computed ? 0 : texte(String(noeud.key.name ?? noeud.key.value))) + valeurs(noeud.value)
        case 'ArrayExpression':
        case 'ObjectExpression':
          return somme(noeud.elements ?? noeud.properties, valeurs)
        default:
          return 0
      }
    }
    /** Ce qu'une cellule porte d'écrit en dur ; -Infinity dès qu'une partie est calculée. */
    function ecrits(noeud) {
      comptes.add(noeud)
      if (noeud.children) return somme(noeud.children, ecrits)
      if (noeud.type === 'JSXText') return Number(noeud.value.trim() !== '')
      return valeurs(noeud.expression) || (montant(noeud) ? 1 : -Infinity)
    }

    return {
      // Les rôles (acces.ts) et le menu (app.ts) se règlent dans le code : les compter ici les marque comme vus.
      'CallExpression[callee.name="acces"]': ({ arguments: droits }) => somme(droits, valeurs),
      'VariableDeclarator[id.name="APP"]': ({ init }) => valeurs(init),
      ':matches(ArrayExpression, ObjectExpression, TemplateLiteral, Literal:not(JSXAttribute > *))'(node) {
        const nombre = comptes.has(node) ? 0 : valeurs(node)
        if (nombre > VALEURS)
          context.report({ node, message: `${nombre} valeurs dans le code (${VALEURS} au plus) : ${REMEDE}.` })
      },
      'JSXElement[openingElement.name.name=/^(td|dd|option)$/]'(node) {
        if (ecrits(node) > 0) compter(node)
      },
      // <strong>1 200 €</strong>, <Ligne montant={1200} /> ; pas les réglages d'un champ ni d'une balise HTML.
      ':matches(JSXText, JSXExpressionContainer, JSXAttribute > Literal):not(JSXOpeningElement[name.name=/^(Champ|[a-z])/] *)'(
        node,
      ) {
        if (!comptes.has(node) && montant(node)) compter(node)
      },
    }
  },
}
