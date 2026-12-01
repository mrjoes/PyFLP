VST
===

.. currentmodule:: pyflp.plugin

For an instrument or mixer effect with recognized VST3 state, use
:attr:`VSTPlugin.vst3_state` to read the component and optional controller
streams. These are plugin-owned bytes, not decoded parameters or a standalone
``.vstpreset`` file. :attr:`VSTPlugin.state` still contains the whole wrapper
state field and remains available for both VST2 and VST3.

.. autoclass:: VST3State
   :members:

.. autoclass:: VSTPlugin
   :members:

   .. tab-set::

      .. tab-item:: Settings

         .. image:: /img/plugin/wrapper/settings.png

         .. autoclass:: pyflp.plugin::VSTPlugin._AutomationOptions
            :members:
         .. autoclass:: pyflp.plugin::VSTPlugin._MIDIOptions
            :members:
         .. autoclass:: pyflp.plugin::VSTPlugin._UIOptions
            :members:

      .. tab-item:: Processing

         .. image:: /img/plugin/wrapper/processing.png

         .. autoclass:: pyflp.plugin::VSTPlugin._ProcessingOptions
            :members:

      .. tab-item:: Troubleshooting

         .. image:: /img/plugin/wrapper/troubleshooting.png

         .. autoclass:: pyflp.plugin::VSTPlugin._CompatibilityOptions
            :members:
