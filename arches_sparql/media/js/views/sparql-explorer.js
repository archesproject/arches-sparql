import createVueApplication from 'arches/arches/app/media/js/utils/create-vue-application';
import ArchesSparqlExplorer from '@/arches_sparql/ArchesSparqlExplorer.vue';

createVueApplication(ArchesSparqlExplorer).then((vueApp) => {
    vueApp.mount('#sparql-explorer-mounting-point');
});
