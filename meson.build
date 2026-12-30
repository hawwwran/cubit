project(
  'cubit',
  version: '0.5.0',
  license: 'GPL-3.0-or-later',
  meson_version: '>= 0.60.0',
)

app_id = 'com.hawwwran.cubit'
python = import('python').find_installation('python3')
sharedir = get_option('datadir') / 'cubit'

subdir('cubit')
subdir('data')
subdir('bin')

# The skill and scripts the agent uses. The app copies them to its data folder.
install_subdir('toolbox', install_dir: sharedir, exclude_directories: ['measuring-cube/scripts/__pycache__'])

install_data('LICENSE', install_dir: get_option('datadir') / 'licenses' / app_id)
