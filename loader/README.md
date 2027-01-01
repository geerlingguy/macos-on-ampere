# MalumAmpere.efi

UEFI loader for Malum on the Altra. See [../docs/BOOT-FLOW.md](../docs/BOOT-FLOW.md).

Built natively on Linux on the Astra with [gnu-efi](https://github.com/ncroxon/gnu-efi). From your computer:

```bash
harness/astra-build   # writes build/efi/MalumAmpere.efi
```

It boots `EFI/malum/payload.bin`, built by `harness/astra-pack`. Without a payload it prints the board inventory. If the payload is invalid or built for another board, it waits 30 s and returns to the boot manager.

| File | Contents |
|---|---|
| `main.c` | Entry point |
| `boot.c` | Payload checks, memory, handoff to the EL2 stub |
| `inventory.c` | Board inventory |
| `util.c` | Printing and ACPI table lookup |
