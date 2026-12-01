"""Configuração do empacotamento Panda3D para Android.

Build em Linux/macOS com Panda3D 1.11+: python setup.py bdist_apps
"""
from setuptools import setup

ANDROID_PRC = """
load-display pandagles2
aux-display pandagles
window-type onscreen
"""

setup(
    name="boneca-digital",
    version="0.1.0",
    description="Protótipo offline da Boneca Digital Interativa",
    packages=["android"],
    install_requires=["panda3d-gltf>=1.2.1,<2"],
    options={
        "build_apps": {
            "platforms": ["android"],
            "gui_apps": {
                "boneca-digital": "main.py",
            },
            "application_id": "br.edu.bonecadigital",
            "android_version_code": 1,
            "android_abis": ["arm64-v8a"],
            "android_min_sdk_version": 21,
            "android_target_sdk_version": 36,
            # O Panda3D usa math internamente em direct.directnotify. O
            # detector automático do build_apps não o inclui neste runtime.
            "include_modules": {"*": ["math"]},
            "plugins": [
                "pandagles2",
                "pandagles",
                "p3openal_audio",
            ],
            "include_patterns": [
                "assets/boneca_3d/grab3d-lowpoly-character-welcome.bam",
                "assets/fundo_e_sombra_boneca/*.png",
                "assets/ui/*.png",
                "assets/audio/*.wav",
            ],
            # O BAM é gerado antes da build pelo gltf2bam. Evita que build_apps
            # converta o GLB usando o loader Python e crie um BAM incompatível.
            "bam_model_extensions": [],
            "extra_prc_data": ANDROID_PRC,
        },
    },
)
