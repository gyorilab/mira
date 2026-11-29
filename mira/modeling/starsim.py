"""This module implements generation into Starsim models in Starsim's JSON
format, see https://starsim.org. A model generated this way can be loaded
with ``starsim.import_from``.
"""

__all__ = ["StarsimModel", "template_model_to_starsim_json"]

import json
import keyword
from collections import Counter

import sympy

from mira.metamodel import TemplateModel

from . import Model


def _n(name: str) -> str:
    return f'{name}_' if keyword.iskeyword(name) else name


class StarsimModel:
    """A class representing a Starsim model."""

    def __init__(self, model: Model):
        """Instantiate a Starsim model from a generic transition model.

        Parameters
        ----------
        model:
            The pre-compiled transition model
        """
        self.states = [_n(var.concept.name)
                       for var in model.variables.values()]
        self.parameters = {_n(p.key): p.value
                           for p in model.parameters.values()
                           if not p.placeholder}
        state_names = {var.concept.name for var in model.variables.values()}

        self.transitions = {}
        for idx, transition in enumerate(model.transitions.values()):
            consumed = Counter(var.concept.name
                               for var in transition.consumed)
            produced = Counter(var.concept.name
                               for var in transition.produced)
            # A concept that is both consumed and produced cancels out
            sources = list((consumed - produced).elements())
            destinations = list((produced - consumed).elements())
            if len(sources) > 1 or len(destinations) > 1:
                raise ValueError(
                    f'Transition {transition.key} has more than one source '
                    f'or destination, which Starsim does not support.')

            rate = transition.template.rate_law
            # Without a rate law, use mass action with a new rate parameter
            # that has no value
            if rate is None:
                self.parameters[f'rate_{idx}'] = None
                rate = sympy.Symbol(f'rate_{idx}') * sympy.Mul(*[
                    sympy.Symbol(var.concept.name) for var in
                    transition.consumed + transition.control
                ])
            # Starsim rates are per person in the source state, while
            # the rates of transitions without a source are totals
            if sources:
                rate = sympy.cancel(rate / sympy.Symbol(sources[0]))
            # Starsim reads the number of people in state X as X.n
            rate = rate.subs({
                symbol: sympy.Symbol(f'{_n(symbol.name)}.n')
                if symbol.name in state_names
                else sympy.Symbol(_n(symbol.name))
                for symbol in rate.free_symbols
            })
            source = _n(sources[0]) if sources else 'unborn'
            destination = _n(destinations[0]) if destinations else 'dead'
            self.transitions[f't{idx + 1}'] = \
                f'{source} >> {destination} @ {rate}'

        self.initials = {}
        parameter_values = {sympy.Symbol(p.key): p.value
                            for p in model.parameters.values()
                            if not p.placeholder and p.value is not None}
        initials = [var.data['expression'] for var in
                    model.variables.values()]
        if all(initial is not None for initial in initials):
            initials = [initial.subs(parameter_values)
                        for initial in initials]
            if all(initial.is_number for initial in initials):
                self.initials = {
                    state: float(initial)
                    for state, initial in zip(self.states, initials)
                }

    def to_json(self) -> dict:
        """Return the model as a dict in Starsim's JSON format."""
        # Starsim takes states that no transition links to the first state
        # to be counts of something other than people, unless declared
        disease = {
            'name': 'model',
            'pars': self.parameters,
            'states': [{'name': state, 'people': True}
                       for state in self.states],
            'transitions': self.transitions,
        }
        js = {
            'starsim': '4.0.0',
            'solver': 'ode',
            'diseases': [disease],
        }
        if self.initials:
            disease['init_n'] = self.initials
            js['total_pop'] = sum(self.initials.values())
        return js

    def to_json_file(self, fname, **kwargs):
        """Write the model to a file in Starsim's JSON format."""
        with open(fname, 'w') as fh:
            json.dump(self.to_json(), fh, **kwargs)


def template_model_to_starsim_json(tm: TemplateModel) -> dict:
    """Return a model in Starsim's JSON format from a template model."""
    return StarsimModel(Model(tm)).to_json()
