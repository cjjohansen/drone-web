"""The roles of the app's actors, and the demo person of each role for Development sign-in.

The kit's new-app.mjs writes this file from its parameters: the role of each actor in the Kairos model, and the
demo person of that role in the model's seed file (the same ids as the web's dev picker). The slices import the role
constants from here: `from ..roles import <ROLE>`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Person:
    id: str
    name: str


PRODUCT_LIFECYCLE_MANAGER = "product-lifecycle-manager"  # the role of the ProductLifecycleManager actor

# Every role of the app, in the order of the kit parameters.
ALL_ROLES: tuple[str, ...] = (PRODUCT_LIFECYCLE_MANAGER,)

# role -> the demo person who signs in with that role in Development.
DEMO_PEOPLE: dict[str, Person] = {
    PRODUCT_LIFECYCLE_MANAGER: Person("8d0c6f4e-2b1a-4c3d-9e5f-0a1b2c3d4e51", "Demo product lifecycle manager"),
}

# Demo mode (Settings.demo_anonymous) signs a request with no sign-in in as this person, with every role.
DEMO_USER = Person("8d0c6f4e-2b1a-4c3d-9e5f-0a1b2c3d4e51", "Demo product lifecycle manager")
