import numpy
import pytest
import sympy

from mira.examples.sir import sir_parameterized
from mira.metamodel import *
from mira.modeling import Model
from mira.modeling.ode import OdeModel, simulate_ode_model
from mira.modeling.starsim import StarsimModel, \
    template_model_to_starsim_json


def two_group_sir():
    S1, S2, I1, I2 = (Concept(name=n) for n in ['S1', 'S2', 'I1', 'I2'])
    s1, s2, i1, i2, b, N = sympy.symbols('S1 S2 I1 I2 b N')
    templates = [
        ControlledConversion(subject=S1, outcome=I1, controller=I2,
                             rate_law=b * s1 * i2 / N),
        ControlledConversion(subject=S2, outcome=I2, controller=I1,
                             rate_law=b * s2 * i1 / N),
    ]
    parameters = {'b': Parameter(name='b', value=0.3),
                  'N': Parameter(name='N', value=1000)}
    initials = {c.name: Initial(concept=c, expression=sympy.Float(v))
                for c, v in [(S1, 490), (S2, 490), (I1, 10), (I2, 10)]}
    return TemplateModel(templates=templates, parameters=parameters,
                         initials=initials)


def test_two_group_transitions():
    js = template_model_to_starsim_json(two_group_sir())
    disease = js['diseases'][0]
    assert disease['transitions'] == {'t1': 'S1 >> I1 @ I2.n*b/N',
                                      't2': 'S2 >> I2 @ I1.n*b/N'}
    assert disease['init_n'] == {'S1': 490, 'S2': 490, 'I1': 10, 'I2': 10}
    assert js['total_pop'] == 1000


def test_birth_death():
    X, Y = Concept(name='X'), Concept(name='Y')
    k = sympy.Symbol('k')
    templates = [
        NaturalProduction(outcome=X, rate_law=k),
        NaturalDegradation(subject=X, rate_law=k * sympy.Symbol('X')),
        ControlledProduction(outcome=X, controller=Y,
                             rate_law=k * sympy.Symbol('Y')),
    ]
    tm = TemplateModel(templates=templates,
                       parameters={'k': Parameter(name='k', value=0.1)})
    transitions = template_model_to_starsim_json(tm)['diseases'][0][
        'transitions']
    assert transitions == {'t1': 'unborn >> X @ k',
                           't2': 'X >> dead @ k',
                           't3': 'unborn >> X @ Y.n*k'}


def test_keyword_parameter():
    template = NaturalDegradation(subject=Concept(name='X'))
    template.set_mass_action_rate_law('lambda')
    tm = TemplateModel(templates=[template],
                       parameters={'lambda': Parameter(name='lambda',
                                                       value=0.1)})
    disease = template_model_to_starsim_json(tm)['diseases'][0]
    assert disease['pars'] == {'lambda_': 0.1}
    assert disease['transitions'] == {'t1': 'X >> dead @ lambda_'}


def test_multiple_destinations():
    A, B, C = Concept(name='A'), Concept(name='B'), Concept(name='C')
    template = MultiConversion(subjects=[A], outcomes=[B, C],
                               rate_law=sympy.Symbol('A'))
    with pytest.raises(ValueError):
        template_model_to_starsim_json(TemplateModel(templates=[template]))


@pytest.mark.parametrize('tm', [sir_parameterized, two_group_sir()])
def test_matches_ode(tm, tmp_path):
    ss = pytest.importorskip('starsim')
    fname = tmp_path / 'model.json'
    StarsimModel(Model(tm)).to_json_file(fname)
    sim = ss.import_from(fname, stop=10, verbose=False)
    sim.run(verbose=0)

    times = numpy.linspace(0, 10, 11)
    ode_y = simulate_ode_model(OdeModel(Model(tm), initialized=True), times)
    for idx, var in enumerate(Model(tm).variables.values()):
        starsim_y = numpy.asarray(sim.results['model'][var.concept.name])
        assert numpy.allclose(starsim_y, ode_y[:, idx], rtol=1e-4)
