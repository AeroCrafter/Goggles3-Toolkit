EW UI vtable probe on G3 fw 01.00.1600 (injected UI, mod_analog_switch v0.1-probe).

analog-switch.log contains, for each candidate class vtable:
  * resolved exported method addresses (dlsym)
  * libew base from dladdr
  * every non-null vtable slot as (runtime_ptr - libew_base) offset

Offline mapping (nm -D on the pulled /system/lib64/libew_gls.so, bias 0x2D50000)
identified Size/At/Init slots for:
  - DuMenuItemsDataSourcePlayerRadioGroupMenu  [11] Size [12] At
  - DuStatusMenuUavSwitchDataSource            [23] Size [24] At (StatusMenuDataSource base)
  - DuStatusMenuUavSwitchIndexedImageMenuItem  item class slots 54/55/56/57/58
  - DuStatusMenuUavSwitchButton                activateAction entry point
See docs/UI-INTEGRATION-PLAN.md for the plan built on top of this.
