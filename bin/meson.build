configure_file(
  input: 'cubit.in',
  output: 'cubit',
  configuration: {'PYTHON': python.full_path(), 'PURELIB': python.get_install_dir()},
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)
