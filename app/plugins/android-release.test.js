const { expo } = require('../app.json');

it('keeps code and resource shrinking enabled together for Android releases', () => {
  const buildProperties = expo.plugins.find(
    (plugin) => Array.isArray(plugin) && plugin[0] === 'expo-build-properties',
  );
  expect(buildProperties?.[1].android).toMatchObject({
    enableMinifyInReleaseBuilds: true,
    enableShrinkResourcesInReleaseBuilds: true,
  });
});
